"""Fit soldier wrists while keeping the traced grips, gear and action timing.

The finger rig's Grasp markers are children of the wrists. Rotating a hand
alone would push its marker off the handle. Solve the shoulder, upper arm,
forearm and wrist together, then convert the corrections to local rotations.
"""

from itertools import pairwise

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from scripts.sprite_trace.campaign.temporal_audit import neighbors

from halberd_hands import frame
from repair_cast import append_track, tracks_for, validate
from stock_playback import world_matrices

# Native frame, half-width, XYZ offset in pixels, wrist constraint strength.
# A free hand may move its grip point. A loaded wrist must turn around it.
ARCS = {
    ("Soldier A", "Left", "DrinkingAle"): [(8.875, 0.58, [0.76, 0.35, 0.72], 0)],
    ("Soldier A", "Right", "TransitionWaitingAlertedWaitingUpright"): [
        (6, 1.55, [-0.95, 0.36, -0.58], 0)
    ],
    ("Soldier A", "Right", "Pointing"): [
        (0.6, 0.47, [-0.72, 0.92, 0.6], 0),
        (8.32, 0.44, [-0.4, 0.29, 0.12], 0),
    ],
    ("Soldier A", "Right", "TransitionCharging"): [(1.07, 0.6, [-0.2, -1, 0.76], 45)],
    ("Soldier A", "Left", "TransitionCharging"): [(1.07, 0.6, [-0.44, 0.2, -0.55], 45)],
    ("Soldier B", "Left", "StrikingStraightStrongSword"): [
        (0.43, 0.35, [0.55, 0.88, 0.68], 0)
    ],
    ("Soldier B", "Right", "TransitionWaitingSwordParryingSword"): [
        (0.56, 0.52, [-0.31, -1.12, -1.13], 90)
    ],
    ("Soldier B", "Left", "TransitionWaitingSwordParryingSword"): [
        (0.56, 0.52, [0.72, -0.37, -0.43], 72)
    ],
}


def targets(bank, side, action, frame):
    free = np.zeros((len(frame), 3))
    wrist = np.zeros_like(free)
    weight = np.zeros(len(frame))
    for center, width, offset, hold in ARCS.get((bank, side, action), ()):
        pulse = np.maximum(0, 1 - ((frame - center) / width) ** 2) ** 2
        if hold:
            wrist += pulse[:, None] * offset
            weight += hold * pulse
        else:
            free += pulse[:, None] * offset
    return free, wrist, weight


def timeline(a, bank):
    """Use actual times for the native frame coordinate on densely sampled clips."""
    poses, links, frame, closed = [], [], [], []
    spans = {}
    for c in a.a.animations:
        tr = tracks_for(a, c)
        w = world_matrices(a, tr)
        clock = a.get(c.samplers[0].input).ravel()
        knots = np.r_[0, np.cumsum([v[0] + 1 for v in c.extras["frames"]]) * 0.04]
        if len(clock) != len(w) or not np.isclose(clock[-1], knots[-1]):
            raise ValueError(f"Unexpected timing in {c.name}")
        frame.extend(np.interp(clock[:-1], knots, np.arange(len(knots))))
        sl = slice(len(poses), len(poses) + len(w) - 1)
        poses.extend(w[:-1])
        spans[c.name] = sl
        links.extend(pairwise(range(sl.start, sl.stop)))
        if c.extras["loop"] and len(w) > 2:
            links.append((sl.stop - 1, sl.start))
        closure = np.zeros((len(w) - 1, 2))
        for k, side in enumerate(("Right", "Left")):
            key = side + "Curl1", "rotation"
            if key in tr:
                closure[:, k] = Rotation.from_quat(
                    tr[key][:-1]
                ).magnitude() / np.radians(67)
        closed.extend(closure)
    for name, sl in spans.items():
        first, last = neighbors(name, set(spans), bank + "00")
        if first:
            links.append((spans[first].stop - 1, sl.start))
        if last:
            links.append((sl.stop - 1, spans[last].start))
    return np.array(poses), spans, np.array(links), np.array(frame), np.array(closed)


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x / norm(x)[..., None].clip(1e-8)


def dot(a, b):
    return (a * b).sum(-1)


def rotations(v):
    """Normalized quaternions give a finite derivative at the identity."""
    q = torch.nn.functional.normalize(
        torch.cat((v * 0.5, torch.ones_like(v[:, :, :1])), 2), dim=-1
    )
    b, c, d, t = q.unbind(-1)
    z = b * 0
    k = torch.stack([z, -d, c, d, z, -b, -c, b, z], -1).view(-1, v.shape[1], 3, 3)
    return torch.eye(3) + 2 * (k * t[:, :, None, None] + k @ k)


def solve(a, bank, side, px, w, spans, links, frames, closed):
    bind = a.transforms()
    shield = bank == "Soldier A"
    left = side == "Left"
    chain = [a.names[side + j] for j in ("Shoulder", "Arm", "ForeArm", "Hand")]
    elbow, hand = chain[2:]
    points = w[:, :, :3, 3][:, chain + [a.names[side + "Grasp"]]] * px
    s, upper, e, wrist, grip = points.transpose(1, 0, 2)
    palm_frame = w[:, hand, :3, :3] @ np.linalg.solve(
        bind[hand, :3, :3], frame(side) * np.array([-1 if left else 1, -1, 1])[None, :]
    )
    forearm = unit(wrist - e)
    neutral = unit(
        w[:, hand, :3, :3]
        @ np.linalg.solve(bind[hand, :3, :3], bind[hand, :3, 3] - bind[elbow, :3, 3])
    )
    palm = unit(palm_frame @ np.array([-1.1, 3.52, 0.55]))
    axis = unit(w[:, a.names["Shield" if shield and left else "Sword"], :3, 1])
    shaft = palm_frame[:, :, 2]
    strength = closed[:, int(left)]
    held = strength > 0.5
    if shield and not left:
        held[spans["DrinkingAle"]] = False
    if left and not shield:
        for name in ("ExtractingArrowSword", "ExtractingArrowUpright"):
            if name in spans:
                held[spans[name]] = False
    aim = dot(shaft, axis)
    held &= (norm(axis) > 0.9) & (aim > 0.25)
    local = np.linalg.solve(w[:, elbow, :3, :3], w[:, hand, :3, :3]) @ np.linalg.solve(
        bind[hand, :3, :3], bind[elbow, :3, :3]
    )
    trace = np.trace(local, axis1=1, axis2=2)
    free, arc, power = map(
        np.concatenate,
        zip(*(targets(bank, side, k, frames[sl]) for k, sl in spans.items())),
    )
    active = (
        (dot(forearm, neutral) < np.cos(np.radians(52)))
        | (dot(forearm, palm) < np.cos(np.radians(58)))
        | (held & (aim < np.cos(np.radians(9))))
        | (trace < 1.46)
        | (norm(free) > 0.0005)
        | (power > 0)
    )
    if shield:
        board = w[:, a.names["Shield"]]
        normal = unit(board[:, :3, 2])
        plane = board[:, :3, 3] * px
        depth = dot(points[:, 1:4] - plane[:, None], normal[:, None])
        margin = (
            np.array([-1.7, -1.15, -0.38]) if left else np.array([-2.2, -1.2, -0.55])
        )
        loaded = (closed[:, 1] > 0.95) & (norm(normal) > 0.99)
        if left:
            active |= (depth > margin).any(1) & loaded
    # Link through both ends of a loop and the adjacent entry/exit clips.
    for _ in range(5):
        active[links[active[links].any(1)].ravel()] = True
    idx = np.flatnonzero(active)
    if not len(idx):
        return
    before, after = links[active[links].any(1)].T

    def t(v):
        return torch.as_tensor(v[idx], dtype=torch.float64)

    def sq(x):
        return (x * x).sum()

    reach = t(np.diff(points, axis=1))
    goal = t(grip + free - s)
    original = t(points[:, 1:4] - s[:, None])
    upper_arm = t(unit(e - upper))
    fore = t(forearm)
    relaxed = t(neutral)
    knuckles = t(palm)
    handle = t(shaft)
    axis_goal = t(axis)
    importance = t(
        np.clip((aim - 0.25) / 0.45, 0, 1) * held * (strength * 2 - 1).clip(0, 1)
    )
    relative = t(
        w[:, hand, :3, :3]
        @ np.linalg.solve(bind[hand, :3, :3], bind[elbow, :3, :3])
        @ np.linalg.inv(w[:, elbow, :3, :3])
    )
    wanted = t(arc)
    weight = t(power)
    if shield:
        axes = t(normal)
        plane_pos = t(plane - s)
        limit = t(np.maximum(depth - (0.45 if left else 0), margin))
        mask = t(loaded[:, None])
    # Permit larger corrections across big native steps than between closely
    # spaced playback samples. Inactive neighbors get an identity correction.
    lookup = np.full(len(w), len(idx))
    lookup[idx] = np.arange(len(idx))
    i, j = lookup[before], lookup[after]
    travel = np.maximum(norm(grip[before] - grip[after]), norm(e[before] - e[after]))
    angle = np.rad2deg(np.arccos(dot(forearm[before], forearm[after]).clip(-1, 1)))
    turn = (
        np.linalg.norm(w[before, hand, :3, :3] - w[after, hand, :3, :3], axis=(1, 2))
        / 0.01
    )
    ratio = torch.as_tensor(
        np.clip(np.maximum(np.maximum(travel / 4, angle / 25), turn / 0.75), 0.18, 1.0)[
            :, None
        ]
    )
    cap = 0.05 + 0.18 * ratio

    def loss(x, contact):
        delta = torch.tensor(x.reshape(-1, 4, 3), requires_grad=True)
        rot = rotations(delta)
        positions = (rot @ reach[:, :, :, None]).squeeze(-1).cumsum(1)
        diff = positions[:, :3] - original

        def move(k, v):
            return (rot[:, k] @ v[:, :, None]).squeeze(-1)

        arm = move(2, fore)
        bend = dot(arm, move(3, relaxed))
        curve = dot(arm, move(3, knuckles))
        align = dot(move(3, handle), axis_goal)
        flex = dot(move(1, upper_arm), arm)
        twist = (rot[:, 3] @ relative * rot[:, 2]).sum((1, 2))
        cost = (
            contact * sq(positions[:, 3] - goal)
            + 4 * sq(diff[:, 0])
            + 0.41 * sq(diff[:, 1])
            + 0.35 * sq(diff[:, 2])
        )
        cost += (weight[:, None] * (diff[:, 2] - wanted).square()).sum()
        if shield:
            depth = dot(positions[:, :3] - plane_pos[:, None], axes[:, None])
            cost += (42 if left else 75) * sq(mask * torch.relu(depth - limit))
            if left:
                # The wrist may yield slightly to the board. Keep it from
                # folding back completely when the shield turns across him.
                cost += (
                    150 * sq(torch.relu(0.11 - bend))
                    + 75 * sq(torch.relu(0.10 - curve))
                    + 55 * sq(torch.relu(0.55 - twist))
                )
                cost += 220 * sq(importance * torch.relu(0.91 - align))
        cost += (
            8 * sq(delta[:, 0])
            + 0.68 * sq(delta[:, 1])
            + 0.52 * sq(delta[:, 2])
            + 0.23 * sq(delta[:, 3])
        )
        cost += 155 * sq(torch.relu(0.505 - bend)) + 77 * sq(torch.relu(0.425 - curve))
        cost += 24 * sq(torch.relu(0.99 - twist)) + 20 * sq(torch.relu(-0.81 - flex))
        cost += 82 * (importance * (1 - align)).sum() + 515 * sq(
            importance * torch.relu(0.988 - align)
        )
        padded = torch.cat([delta, torch.zeros_like(delta[:1])])
        speed = torch.linalg.vector_norm(padded[i] - padded[j], dim=-1)
        cost += 24 * sq(speed / torch.sqrt(ratio))
        cost += 520 * sq(torch.relu(speed - cap))
        cost += 50 * sq(torch.relu(torch.linalg.vector_norm(delta, dim=-1) - 1.4))
        cost.backward()
        return float(cost.detach()), delta.grad.numpy().ravel()

    x = np.zeros(len(idx) * 12)
    for penalty in (8, 150, 2400):
        result = minimize(
            loss,
            x,
            args=(penalty,),
            method="L-BFGS-B",
            jac=True,
            options={"maxiter": 140, "maxcor": 18},
        )
        if result.status not in (0, 1) or not np.isfinite(result.fun):
            raise ValueError(f"{bank} {side} arm fit failed: {result.message}")
        x = result.x
    correction = rotations(torch.tensor(x.reshape(-1, 4, 3)))
    missed = (correction @ reach[..., None]).squeeze(-1).sum(1) - goal
    if torch.linalg.vector_norm(missed, dim=1).max() > 0.09:
        raise ValueError(f"Lost {bank} {side} hand contact")
    world = w[:, chain, :3, :3].copy()
    world[idx] = correction.numpy() @ world[idx]
    parent = next(k for k, node in enumerate(a.nodes) if chain[0] in node.children)
    parents = np.concatenate([w[:, parent, None, :3, :3], world[:, :-1]], axis=1)
    local = np.linalg.solve(parents, world)
    for c in a.a.animations:
        sl = spans[c.name]
        if active[sl].any():
            for slot, node in enumerate(chain):
                q = Rotation.from_matrix(local[sl, slot]).as_quat()
                yield c.name, node, validate(
                    np.vstack([q, q[0]]), "rotation", len(q), c.extras["loop"]
                )


def fit(a, doc, binary, bank, px):
    data = timeline(a, bank)
    clips = {c["name"]: c for c in doc["animations"]}
    for side in ("Right", "Left"):
        for name, node, values in solve(a, bank, side, px, *data):
            append_track(doc, binary, clips[name], (node, "rotation"), values)

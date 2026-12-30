"""Fit soldiers' elbows around the breastplate on the smooth restored banks."""

import argparse
from pathlib import Path

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import exp, unit
from guard_restore_playback import insert, midpoint, write_tracks
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import read
from repair_cast import save, validate
from soldier_restore_arms import rotations
from stock_playback import world_matrices

SIDES = ("Right", "Left")
JOINTS = ("Shoulder", "Arm", "ForeArm", "Hand", "Grasp")


def enabled(name):
    return name.startswith(
        ("Striking", "Parrying", "RaisingShield", "LoweringShield")
    ) or name in {
        "WaitingUpright",
        "WaitingUprightBored",
        "WaitingUprightBoredRandom",
        "WaitingAlerted",
        "WaitingSword",
        "ExecutingSword",
        "Menacing",
        "TransitionWaitingSwordMenacing",
        "TransitionMenacingWaitingSword",
        "TransitionWaitingSwordParryingSword",
        "TransitionParryingSwordWaitingSword",
        "TransitionRaisingSword",
        "TransitionLoweringSword",
        "WalkingSword",
        "WalkingBackwardsSword",
        "StrafingRightSword",
        "StrafingLeftSword",
        "TransitionWaitingUprightBoredWaitingUpright",
        "TransitionWaitingUprightWaitingUprightBored",
        "TransitionWaitingAlertedWaitingUpright",
        "TransitionWaitingUprightWaitingAlerted",
    }


def tensor(a):
    return torch.as_tensor(a, dtype=torch.float64)


def length(a):
    return torch.linalg.vector_norm(a, dim=-1)


def sq(a):
    return (a * a).sum()


def fit(m, bank, px, clip, w, t):
    # World-space correction on each bone preserves its original length.
    # A common displacement of both hands and the greatsword keeps their
    # ordering and spacing independent of which way the blade is facing.
    two = bank == "Soldier B"
    name = clip["name"]
    n = len(w)
    bind = m.transforms()
    nodes = np.array([[m.names[s + j] for j in JOINTS] for s in SIDES])
    points = tensor(w[:, nodes][:, :, :, :3, 3] * px)
    lever = torch.diff(points, dim=2)
    arms = w[:, nodes[:, :-1], :3, :3]
    rest = bind[nodes[:, :-1], :3, :3]
    pose = tensor(arms @ np.linalg.inv(rest))

    def point(j):
        return tensor(w[:, m.names[j], :3, 3] * px)

    shell = torch.stack(
        [point(k) for k in ("Hips", "Spine02", "Spine01", "Spine", "neck", "Head")]
        + [0.6 * point("Head") + 0.4 * point("head_end")],
        dim=1,
    )
    sizes = tensor([5.1, 5.45, 5.85, 5.85, 4.0, 4.7, 5.2])
    chest = m.names["Spine"]
    forward = tensor(
        unit((w[:, chest, :3, :3] @ np.linalg.inv(bind[chest, :3, :3]))[:, :, 2])
    )
    hilt = point("Sword")
    axis = tensor(unit(w[:, m.names["Sword"], :3, 1]))
    a0 = points[:, 0, -1] - hilt
    moving = (
        two
        or name.endswith(("Sword", "Smalltalk"))
        or name in ("Menacing", "TransitionWaitingSwordMenacing")
    )
    if not two:
        board = point("Shield")
        board_axis = tensor(unit(w[:, m.names["Shield"], :3, :3].transpose(0, 2, 1)))
        # Leave sheath insertion and withdrawal on their existing paths.
        moving = moving and name not in (
            "TransitionRaisingSword",
            "TransitionLoweringSword",
        )
    # Fit the draw with both prop transforms fixed. The free resting hand
    # can settle against the belt when the blade is in its scabbard.
    locked = not moving
    free = ((length(a0) - 2.0).clamp(0, 3) / 3) if locked else tensor(np.zeros(n))
    move = tensor(np.ones(n) if moving else np.zeros(n))
    if not two and moving:
        # Keep the scabbard, shield and their handles fixed. Taper blade
        # translation to zero before any part of the blade reaches the
        # rectangular box enclosing the shield, straps and grip.
        local = (hilt - board)[:, None] + axis[:, None] * tensor(
            np.linspace(-4.6, 27.0, 33)
        )[None, :, None]
        rel = local @ board_axis.transpose(-1, -2)
        spare = (rel.abs() - tensor([10.0, 14.5, 3.0])).amax(2)
        # Allow extra room for the quillons near the base.
        radius = tensor(np.where(np.linspace(-4.6, 27.0, 33) < 5.4, 4.0, 1.5))
        move = ((spare - radius).amin(1) / 5).clamp(min=0, max=1)
        for _ in range(2):
            move = torch.minimum(
                move, torch.minimum(torch.roll(move, 1), torch.roll(move, -1))
            )
    i = np.arange(n if clip["extras"]["loop"] else n - 1)
    j = (i + 1) % n
    rate = tensor(np.clip(0.032 / np.diff(t)[i], 0.25, 8))
    # A front-facing seed prevents an arm deep inside a tunic from
    # converging to the closer but incorrect exit through the back.
    sample = points[:, :, 2:]
    delta = sample[:, :, :, None] - shell[:, None, None]
    overlap = (sizes + 2.35 - length(delta)).amax(-1)
    depth = (delta[:, :, :, 3] * forward[:, None, None]).sum(-1)
    push = (overlap + 0.3).clamp(min=0, max=6) * (depth > -4)
    guide = sample + push[..., None] * forward[:, None, None]
    padding = tensor([2.4, 2.4, 2.1, 2.05, 2.15])
    blade_samples = tensor(np.linspace(-4, 33 if two else 26, 15))
    blade = hilt[:, None] + axis[:, None] * blade_samples[None, :, None]

    def loss(x, penalty):
        var = tensor(x.reshape(n, 7, 3)).requires_grad_()
        dr = rotations(var[:, :6]).view(n, 2, 3, 3, 3)
        correction = torch.cat([dr, torch.eye(3).expand(n, 2, 1, 3, 3)], dim=2)
        pts = points[:, :, :1] + torch.cumsum(
            (correction @ lever[..., None]).squeeze(-1), dim=2
        )
        upper, elbow, wrist, grasp = pts.unbind(2)
        shift = var[:, 6:] * 5
        right = shift[:, 0] * (move + free)[:, None]
        left = right if two else torch.zeros_like(right)
        goal = torch.stack([right, left], 1)
        cost = penalty * sq(grasp - points[:, :, -1] - goal)
        centers = torch.stack(
            [elbow, 0.5 * (wrist + elbow), wrist, grasp, 0.35 * upper + 0.65 * elbow],
            dim=2,
        )
        d = length(centers[:, :, :, None] - shell[:, None, None])
        cost += 2.9 * sq(torch.relu(sizes + padding[None, None, :, None] - d))
        cost += 0.5 * sq((pts[:, :, 1:] - guide) * (push > 0.4)[..., None])
        cost += (
            0.105 * sq(pts - points[:, :, 1:])
            + 0.65 * sq(shift)
            + 1.55 * sq(right * move[:, None])
            + 5.0 * sq(torch.relu(length(right) - 2.4) * move)
        )
        cost += 9 * sq(var[:, [0, 3]]) + 1.25 * sq(var[:, :6])
        metrics = correction @ pose
        gap = 0.25 * ((metrics[:, :, 1:] - metrics[:, :, :-1]) ** 2).sum((-2, -1))
        cost += sq(
            torch.relu(gap - tensor([1.54, 1.53, 0.61])) * tensor([1.2, 2.3, 6.65])
        )
        # These shield blocks and cross-body motions have a particularly
        # short reachable arc. Avoid trading elbow clearance for a bent wrist.
        if not two and name in {
            "TransitionLoweringSword",
            "ParryingShield",
            "StrikingRoundRightSword",
            "StrikingSemiroundRightSword",
        }:
            cost += 850 * sq(torch.relu(gap[:, :, 2] - 1.05))
        cost += 2.3 * sq(torch.relu(5.0 - length(grasp[:, 0] - grasp[:, 1])))
        relocated = blade + right[:, None]
        if moving:
            cost += 2.7 * sq(
                torch.relu(
                    sizes + 0.72 - length(relocated[:, :, None] - shell[:, None])
                )
            )
        if not two:
            # Preserve the clearance on the inside of the carried shield.
            v = (centers - board[:, None, None] - left[:, None, None]) @ board_axis[
                :, None
            ].transpose(-1, -2)
            x1, y1, z1 = v.unbind(-1)
            rim = torch.maximum(x1.abs() - 10.0, y1.abs() - 13.0)
            cost += 5 * sq(
                torch.relu(torch.minimum(-rim, z1 + padding[None, None] - 1.15))
            )

        diff = var[i] - var[j]
        cost += 25 * sq(torch.relu(length(diff) - 0.15)) + 52 * sq(
            rate.sqrt()[:, None, None] * diff
        )
        if len(diff) > 1:
            cost += 16 * sq(diff[1:] - diff[:-1])
        cost.backward()
        return cost.item(), var.grad.numpy().ravel()

    x = np.zeros(n * 21)
    for penalty, it in [(6, 52), (130, 42), (1800, 38)]:
        opt = minimize(
            loss,
            x,
            args=(penalty,),
            method="L-BFGS-B",
            jac=True,
            options={"maxiter": it, "maxcor": 12},
        )
        if not np.isfinite(opt.fun):
            raise ValueError(name)
        x = opt.x
    var = tensor(x.reshape(n, 7, 3))
    dr = rotations(var[:, :6]).view(n, 2, 3, 3, 3)
    correction = torch.cat([dr, torch.eye(3).expand(n, 2, 1, 3, 3)], dim=2)
    out = {}
    for idx, chain in enumerate(nodes):
        world = correction[:, idx].numpy() @ arms[:, idx]
        parent = next(k for k, node in enumerate(m.nodes) if chain[0] in node.children)
        parents = np.concatenate([w[:, parent, None, :3, :3], world[:, :-1]], 1)
        local = np.linalg.solve(parents, world)
        for k, r in zip(chain[:-1], local.transpose(1, 0, 2, 3), strict=True):
            out[(m.nodes[k].name, "rotation")] = Rotation.from_matrix(r).as_quat()
    if moving:
        out["Sword", "translation"] = (
            hilt + var[:, 6] * 5 * move[:, None]
        ).numpy() / px
    right = var[:, 6] * 5 * (move + free)[:, None]
    left = right if two else torch.zeros_like(right)
    return out, torch.stack([right, left], 1).numpy()


def close_segments(v, error):
    """Minimum-angle projection to restore an exact wrist target."""
    transform = np.broadcast_to(np.eye(3), (*v.shape[:-1], 3, 3)).copy()
    identity = np.eye(3)
    # Shoulder motion is more expensive than elbow motion.
    weight = np.array([0.22, 1.0, 1.0])[:, None]
    for _ in range(10):
        if np.max(np.linalg.norm(error, axis=-1)) < 0.00005:
            break
        moment = (v * weight).swapaxes(1, 2) @ v
        system = identity * np.trace(moment, axis1=-2, axis2=-1)[:, None, None] - moment
        impulse = np.linalg.solve(system + 0.001 * identity, error[..., None])
        angle = np.cross(v, impulse.swapaxes(1, 2)) * weight
        step = exp(
            angle / np.maximum(np.linalg.norm(angle, axis=-1, keepdims=True) * 5, 1.0)
        )
        update = (step @ v[..., None])[..., 0]
        error = error - (update - v).sum(1)
        transform = step @ transform
        v = update
    return transform


def project(m, w, side, px, tip, hand):
    chain = [m.names[side + j] for j in JOINTS[:4]]
    parent = next(k for k, node in enumerate(m.nodes) if chain[0] in node.children)
    p = w[:, chain][:, :, :3, 3] * px
    rot = w[:, chain, :3, :3].copy()
    reach = close_segments(np.diff(p, axis=1), tip - p[:, -1])
    rot[:, :3] = reach @ rot[:, :3]
    rot[:, 3] = hand
    parents = np.concatenate([w[:, parent, None, :3, :3], rot[:, :-1]], 1)
    local = np.linalg.solve(parents, rot)
    return {
        (side + j, "rotation"): Rotation.from_matrix(x).as_quat().astype("<f4")
        for j, x in zip(JOINTS[:4], local.transpose(1, 0, 2, 3), strict=True)
    }


def refine(m, px, t, tr, inter, post, shift):
    """Keep wrist trajectories relative to their original moving handles."""

    def middle(x):
        return {k: midpoint(v, k[1] == "rotation", inter[k]) for k, v in x.items()}

    for step in range(7):
        a, b = (tr, post) if step == 0 else (middle(tr), middle(post))
        offsets = shift if step == 0 else (shift[1:] + shift[:-1]) * 0.5
        src = world_matrices(m, a)
        dst = world_matrices(m, b)
        active = np.full(len(src), step == 0)
        targets = []
        for i, side in enumerate(SIDES):
            h = m.names[side + "Hand"]
            wrist = src[:, h, :3, 3] * px + offsets[:, i]
            palm = src[:, h, :3, :3]
            active |= np.linalg.norm(dst[:, h, :3, 3] * px - wrist, axis=1) > 0.032
            active |= (
                np.linalg.norm(unit(dst[:, h, :3, :3]) - unit(palm), axis=(1, 2))
                > 0.007
            )
            targets.append((side, wrist, palm))
        if not active.any():
            return t, post
        for side, wrist, palm in targets:
            for k, q in project(
                m, dst[active], side, px, wrist[active], palm[active]
            ).items():
                b[k][active] = q
        if not step:
            continue
        t = insert(t, (t[:-1] + t[1:]) * 0.5, active)
        shift = insert(shift, offsets, active)
        tr = {k: insert(v, a[k], active) for k, v in tr.items()}
        post = {k: insert(v, b[k], active) for k, v in post.items()}
    raise ValueError("Unreachable wrist")


def build(src, dst, only=()):
    if src.resolve() == dst.resolve():
        raise ValueError("Use separate output")
    bank = src.stem
    if bank not in ("Soldier A", "Soldier B"):
        raise ValueError(bank)
    m, d = subset(src, ())
    px = prop_scale(m, bank + "03")
    binary = bytearray(m.data)
    hands = HandSurfaces(m)
    for c in d["animations"]:
        name = c["name"]
        if not enabled(name) or only and name not in only:
            continue
        t, tr, inter = read(m, c)
        w = world_matrices(m, tr)[:-1]
        out, shift = fit(m, bank, px, c, w, t)
        update = {
            k: validate(np.vstack([v, v[0]]), k[1], len(w), c["extras"]["loop"])
            for k, v in out.items()
        }
        shift = np.vstack([shift, shift[[0 if c["extras"]["loop"] else -1]]])
        refined, fitted = refine(m, px, t, tr, inter, tr | update, shift)
        game_keys(c["extras"], refined)
        after = world_matrices(m, fitted)[:-1]
        middle = world_matrices(
            m, {k: midpoint(v, k[1] == "rotation", inter[k]) for k, v in fitted.items()}
        )
        if any(hands.intersections(np.concatenate([after, middle]), px)):
            raise ValueError(f"{name}: fitted hands intersect")
        print(name, len(w), len(after), flush=True)
        write_tracks(m, d, binary, c, t, tr, refined, fitted)
    save(dst, d, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--only", nargs="*")
    torch.set_num_threads(1)
    build(**vars(parser.parse_args()))

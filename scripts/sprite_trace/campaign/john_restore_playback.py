"""Preserve Little John's hand contacts between native keys and balance arm twist.

Run after john_restore on a native-key GLB. The result shares a single clock
per clip and retains every original timestamp for cast_export --native.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_hand import palm_frame
from guard_restore_ik import (
    apply,
    arm,
    corrections,
    exp,
    norm,
    skew,
    transpose,
    turn,
    unit,
)
from guard_restore_playback import insert, midpoint
from halberd import prop_scale
from john_restore import layout
from repair_cast import append_track, save
from stock_playback import world_matrices

SIDES = ("Right", "Left")


def roll(source, axis, theta):
    # A roll about the segment followed by its inverse at the next joint
    # changes the surface twist but leaves the hand transform fixed.
    u, v = exp(theta.T[:, :, None] * axis[:, None, :])
    a, b, c = source.transpose(1, 0, 2, 3)
    return np.stack((a @ u, transpose(u) @ b @ v, transpose(v) @ c), axis=1)


def balance(actor, tr, side, loop):
    """Minimize large deviations from bind and sudden changes on adjacent keys."""
    keys = [(side + name, "rotation") for name in ("Arm", "ForeArm", "Hand")]
    nodes = [actor.nodes[actor.names[k[0]]] for k in keys]
    rest = Rotation.from_quat([n.rotation for n in nodes]).as_matrix()
    axis = unit(np.array([n.translation for n in nodes[1:]]))
    n = len(tr[keys[0]]) - 1
    source = np.stack([Rotation.from_quat(tr[k][:n]).as_matrix() for k in keys], axis=1)
    i = np.arange(n if loop else n - 1)
    j = (i + 1) % n
    x, y = skew(axis)

    def objective(t):
        theta = t.reshape(n, 2)
        mat = roll(source, axis, theta)
        # 1 - cos(angle) has a continuous derivative at the identity.
        gap = 0.25 * np.sum((mat - rest) ** 2, axis=(2, 3))
        diff = mat[i] - mat[j]
        step = 0.25 * np.sum(diff**2, axis=(2, 3))
        bend = np.maximum(gap - [1.25, 1.05, 0.48], 0)
        spike = np.maximum(step - 0.55, 0)
        energy = (
            np.sum(0.18 * theta**2)
            + np.sum(bend**2)
            + np.sum(2 * spike**2 + 0.15 * step)
        )
        g = bend[:, :, None, None] * (mat - rest)
        rate = (2 * spike + 0.075)[:, :, None, None] * diff
        g[i] += rate
        g[j] -= rate

        def dot(u, v):
            return np.sum(u * v, axis=(1, 2))

        a, b, c = mat.transpose(1, 0, 2, 3)
        grad = np.column_stack(
            [
                dot(g[:, 0], a @ x) - dot(g[:, 1], x @ b),
                dot(g[:, 1], b @ y) - dot(g[:, 2], y @ c),
            ]
        )
        return energy, (grad + 0.36 * theta).ravel()

    result = minimize(
        objective,
        np.zeros(2 * n),
        jac=True,
        method="L-BFGS-B",
        bounds=[(-1.3, 1.3)] * (2 * n),
        options={"maxiter": 16},
    )
    if not np.isfinite(result.fun):
        raise ValueError("Invalid arm twist")
    moved = roll(source, axis, result.x.reshape(n, 2))
    for k, m in zip(keys, moved.transpose(1, 0, 2, 3), strict=True):
        q = Rotation.from_matrix(m).as_quat()
        tr[k] = np.vstack([q, q[0 if loop else -1]]).astype("f")


def geometry(actor, side, *, palm_offset=None):
    """Shaft contact in wrist space, optionally displaced as the hand opens."""
    wrist = actor.names[side + "Hand"]
    frame = unit(
        np.linalg.solve(actor.transforms()[wrist, :3, :3], palm_frame(side)).T
    ).T
    center = frame @ layout(side).grasp * 1.22
    if palm_offset is not None:
        center = center + np.asarray(palm_offset) @ frame.T
    return center, frame[:, 2]


def sample(tr, interpolation):
    return {k: midpoint(v, k[1] == "rotation", interpolation[k]) for k, v in tr.items()}


def contact(actor, side, w, px):
    shaft = w[:, actor.names["Staff"]]
    direction = unit(shaft[:, :3, 1])
    origin = shaft[:, :3, 3] * px
    nodes, anchors, bases, rest = arm(actor, side, w, px)
    center, axis = geometry(actor, side)
    point = anchors[:, 3] + bases[:, 3] @ center
    targets = origin + direction * ((point - origin) * direction).sum(1, keepdims=True)
    orientation = bases[:, 3] @ axis

    direction[(direction * orientation).sum(1) < 0] *= -1
    return (
        norm(targets - point)[:, 0],
        norm(orientation - direction)[:, 0],
        nodes,
        (anchors, bases, center, axis, targets, direction, rest),
    )


def active_intervals(tr, side):
    q = tr.get((side + "Curl1", "rotation"))
    if q is None:
        return np.array([], int)
    held = Rotation.from_quat(q).magnitude() > 0.999 * layout(side).pivots[0][2]
    return np.flatnonzero(held[1:] & held[:-1])


def align(anchors, bases, center, axis, target, direction):
    # Four unconstrained joint increments, constrained contact point and tangent.
    segments = np.empty_like(anchors)
    segments[:, :3] = apply(transpose(bases[:, :3]), np.diff(anchors, axis=1))
    segments[:, 3] = center
    pose = bases.copy()
    plane = np.eye(3) - direction[:, :, None] * direction[:, None, :]
    for _ in range(24):
        offsets = np.cumsum(apply(pose, segments)[:, ::-1], axis=1)[:, ::-1]
        drift = target - anchors[:, 0] - offsets[:, 0]
        tilt = turn(pose[:, 3] @ axis, direction)
        if norm(drift).max() < 0.002 and norm(tilt).max() < 0.001:
            return pose
        jac = np.concatenate(
            (-skew(offsets), np.broadcast_to(plane[:, None], (len(pose), 4, 3, 3)) * 4),
            axis=2,
        )
        jac = jac.transpose(0, 2, 1, 3).reshape(len(pose), 6, 12)
        scale = np.repeat([0.15, 1, 1, 1], 3)
        pull = transpose(jac) * scale[None, :, None]
        rhs = np.column_stack([drift, 4 * tilt])
        deltas = (
            pull @ np.linalg.solve(jac @ pull + 0.01 * np.eye(6), rhs[..., None])
        ).reshape(-1, 4, 3)
        pose = (
            exp(
                np.cumsum(
                    deltas / np.maximum(1, norm(deltas).max(1)[:, None] / 0.25), axis=1
                )
            )
            @ pose
        )
    raise ValueError(f"Wrist residual {norm(drift).max()} {norm(tilt).max()}")


def refine(actor, px, tr, interpolation, times, name):
    """Bisect only where the interpolated grip or the staff path breaks contact.

    A single closed hand leads the shaft. With both hands closed, use the
    hand-to-hand line and both wrist axes to resolve its direction, then
    solve the wrists back onto the line. Distances are native pixels.
    """
    for iteration in range(10):
        middle = sample(tr, interpolation)
        selected = np.zeros(len(times) - 1, bool)
        world = world_matrices(actor, middle)
        valid = np.zeros((len(world), 2), bool)
        points = np.zeros((len(world), 2, 3))
        axes = np.zeros_like(points)
        for h, side in enumerate(SIDES):
            valid[active_intervals(tr, side), h] = True
            center, axis = geometry(actor, side)
            palm = world[:, actor.names[side + "Hand"]]
            basis = unit(palm[:, :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)
            points[:, h] = palm[:, :3, 3] * px + basis @ center
            axes[:, h] = basis @ axis
        # During pickup the thumb changes sides between keys six and seven.
        # Let the fingers open for this regrip instead of pinning a flipped fist.
        if name == "StandingUpSword" and iteration == 0:
            for k, v in middle.items():
                if "Curl" in k[0]:
                    v[6] = [0, 0, 0, 1]
            selected[6] = True
            valid[6] = False
        shaft = world[:, actor.names["Staff"]]
        direction = unit(shaft[:, :3, 1])
        target = axes[:, 0].copy()
        both = valid.all(1)
        target[both] = unit(unit(points[both, 0] - points[both, 1]) + axes[both].sum(1))
        if name == "StandingUpSword":
            under = (direction * target).sum(1) < 0
            target[under] *= -1
        # Lead the semi-round cut over the shoulder. The two palm frames
        # straddle a half turn here and their average would reverse the swing.
        if name == "StrikingSemiroundRightSword" and iteration == 0:
            target[1] = [0.0, 1.0, 0.0]
        active = valid[:, 0]
        prev = shaft[:, :3, 3] * px
        rad = points[:, 0] - prev
        rad[both] = points[both].mean(1) - prev[both]
        shift = rad - target * (target * rad).sum(1, keepdims=True)
        move = active & (
            (norm(shift)[:, 0] > 0.095) | (norm(target - direction)[:, 0] > 0.018)
        )
        if move.any():
            r = exp(turn(direction[move], target[move]))
            angles = middle["Staff", "rotation"]
            angles[move] = (
                Rotation.from_matrix(r) * Rotation.from_quat(angles[move])
            ).as_quat()
            middle["Staff", "translation"][move] += shift[move] / px
            world = world_matrices(actor, middle)
            selected |= move
        for h, side in enumerate(SIDES):
            keys = np.flatnonzero(valid[:, h])
            if not len(keys):
                continue
            drift, tilt, nodes, args = contact(actor, side, world[keys], px)
            # Leave room for both fists during crossed-arm counters.
            gap = ((points[:, 0] - points[:, 1]) * target).sum(1)
            extra = np.maximum(8.0 - gap, 0) * both * 0.5
            anchors, bases, center, axis, targets, direction, _rest = args
            targets += (1 - 2 * h) * extra[keys, None] * target[keys]
            drift += extra[keys]
            if name != "StandingUpSword":
                direction = unit(world[keys, actor.names["Staff"], :3, 1])
            needs = (drift > 0.10) | (tilt > np.radians(1.2))
            if not needs.any():
                continue
            keys = keys[needs]
            selected[keys] = True
            pose = align(
                anchors[needs],
                bases[needs],
                center,
                axis,
                targets[needs],
                direction[needs],
            )
            for node, delta in corrections(nodes, bases[needs], pose):
                q = middle[actor.nodes[node].name, "rotation"]
                q[keys] = (
                    Rotation.from_quat(q[keys]) * Rotation.from_rotvec(delta)
                ).as_quat()
        if not selected.any():
            return times, tr
        times = insert(times, (times[1:] + times[:-1]) * 0.5, selected)
        tr = {k: insert(v, middle[k], selected) for k, v in tr.items()}
    raise ValueError("Staff refinement failed to converge")


def read(a, clip):
    tr = {}
    interpolation = {}
    times = a.get(clip["samplers"][0]["input"]).ravel()
    for c in clip["channels"]:
        sampler = clip["samplers"][c["sampler"]]
        if not np.array_equal(a.get(sampler["input"]).ravel(), times):
            raise ValueError("Expected synchronized timelines")
        target = c["target"]
        key = (a.nodes[target["node"]].name, target["path"])
        tr[key] = a.get(sampler["output"])
        interpolation[key] = sampler.get("interpolation", "LINEAR")
    return times, tr, interpolation


def update(a, d, data, px, clip):
    times, tr, interpolation = read(a, clip)
    n = len(times)
    if n != len(clip["extras"]["frames"]) + 1:
        raise ValueError("Expected native keys")
    for side in SIDES:
        balance(a, tr, side, clip["extras"]["loop"])
    if any((s + "Curl1", "rotation") in tr for s in SIDES):
        times, tr = refine(a, px, tr, interpolation, times, clip["name"])
    game_keys(clip["extras"], times)
    if n != len(times):
        index = len(d["accessors"])
        d["accessors"].append(
            {
                "bufferView": len(d["bufferViews"]),
                "componentType": 5126,
                "count": len(times),
                "type": "SCALAR",
                "min": [float(times[0])],
                "max": [float(times[-1])],
            }
        )
        d["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(data), "byteLength": times.nbytes}
        )
        data.extend(times.tobytes())
        for s in clip["samplers"]:
            s["input"] = index
    for (name, kind), v in tr.items():
        if n == len(times) and name not in {
            s + j for s in SIDES for j in ("Arm", "ForeArm", "Hand")
        }:
            continue
        append_track(d, data, clip, (a.names[name], kind), v)
    return len(times) - n


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Specify separate output")
    a, d = subset(path, ())
    if not {"RightCurlThumb1", "Staff"} <= a.names.keys():
        raise ValueError("Run john_restore first")
    px = prop_scale(a, "LittleJohn")
    data = bytearray(a.data)
    total = 0
    for clip in d["animations"]:
        try:
            total += update(a, d, data, px, clip)
        except ValueError as ex:
            raise ValueError(clip["name"]) from ex
    save(output, d, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    print(build(**vars(parser.parse_args())))

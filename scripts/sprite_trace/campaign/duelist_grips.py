"""Articulate the Trainer and Scatlock gloves around the existing weapon traces.

Run from output/cast with the repository root and campaign directory on
PYTHONPATH. Keep the bank filename when writing the intermediate GLB.
Use duelist_playback.py to correct hand intersections and add playback keys.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_ik import arm, corrections, norm, unit, fit, turn
from halberd import prop_scale
from john_restore_playback import balance, read
from repair_cast import append_track, save, validate
from restore_outlaws import rig
from stock_playback import world_matrices

# Model-specific palm scale, shaft center and flexion angles. The shaft
# must touch the thumb and the closing fingertips on both sides.
GRIPS = {
    ("Trainer", "Right"): (
        0.975,
        [0.35571, -3.56738, 0.87],
        [0.66553, 0.32949, 0.64351, 0.93656, -0.43973],
    ),
    ("Trainer", "Left"): (
        0.975,
        [-0.15684, -3.80367, 0.76],
        [0.61775, 0.56278, 0.86521, 0.79513, -0.63722],
    ),
    ("Scatlock", "Right"): (
        1.28,
        [0.97264, -3.5538, -0.48],
        [0.83623, 0.67784, 0.61854, 0.4582, -0.37619],
    ),
    ("Scatlock", "Left"): (
        1.28,
        [0.79229, -3.56709, -0.22],
        [0.91478, 0.84665, 0.62431, 0.62666, -0.41331],
    ),
}


def roles(a, bank, w, px):
    """Identify occupied palms and the desired grasp points along each prop."""
    held = {}
    if bank == "Trainer":
        for side, prop in (("Right", "Sword"), ("Left", "Shield")):
            M = w[:, a.names[prop]]
            center = M[:, :3, 3] * px
            if prop == "Shield":
                center -= M[:, :3, 2] * 2.65
            x = w[:, a.names[side + "Hand"], :3, 3] * px - center
            mask = norm(M[:, :3, 1])[:, 0] > 0.01
            # Use the glove as the anchor if a prior trace put a held
            # weapon out of reach, e.g. while being grabbed.
            remote = mask & (norm(x)[:, 0] > 10)
            center[remote] += x[remote] * 0.84
            held[side] = (mask, center, unit(M[:, :3, 1]))
        return held
    M = w[:, a.names["Axe"]]
    axis = unit(M[:, :3, 1])
    center = M[:, :3, 3] * px
    visible = norm(M[:, :3, 1])[:, 0] > 0.01
    grips = {}
    for side in ("Right", "Left"):
        wrist = w[:, a.names[side + "Hand"], :3, 3] * px
        along = ((wrist - center) * axis).sum(1)
        position = np.clip(along, -6.8, 14.4)
        radial = norm(wrist - center - position[:, None] * axis)[:, 0]
        grips[side] = (position, radial)
    r, dr = grips["Right"]
    l, dl = grips["Left"]
    right = visible & (dr < 9)
    left = visible & (dl < 6)
    # Native traces occasionally stack the wrists on one point. Keep the
    # dominant hand towards the head, reserving room for both gauntlets.
    both = right & left
    midpoint = np.clip((r + l) * 0.5, -2.8, 10.4)
    r[both] = np.maximum(r[both], midpoint[both] + 4)
    l[both] = np.minimum(l[both], midpoint[both] - 4)
    for side, active, pos in (("Right", right, r), ("Left", left, l)):
        held[side] = (active, center + pos[:, None] * axis, axis)
    return held


def solve_arm(a, side, w, px, grip, contacts, clock):
    _, center, axis = grip
    mask, goal, direction = contacts
    nodes, anchors, bases, rest = arm(a, side, w[mask], px)
    target = goal[mask].copy()
    vec = target - anchors[:, 1]
    reach = norm(np.diff(anchors[:, 1:], axis=1)).sum(1) + np.linalg.norm(center)
    target = anchors[:, 1] + unit(vec) * np.minimum(norm(vec), reach * 0.94)
    for seed in (0.5, 0.0, 1.0):
        try:
            poses = fit(
                anchors,
                bases,
                center,
                axis,
                target,
                direction[mask],
                rest,
                clock[mask],
                seed,
            )
            break
        except ValueError as exc:
            if str(exc) != "Could not solve wrist contact":
                raise
    else:
        raise ValueError(f"Unreachable {side}")
    values = {}
    for node, x in corrections(nodes, bases, poses):
        all_delta = np.zeros((len(w), 3))
        all_delta[mask] = x
        values[a.nodes[node].name] = all_delta
    return values


def handle(a, doc, data, px):
    """Fit a leather-wrapped rear grip and brackets to the Trainer's buckler."""
    import trimesh

    disk = doc["meshes"][a.nodes[a.names["Shield"]].mesh]["primitives"][0]
    attrs = disk["attributes"]
    parts = [
        trimesh.creation.cylinder(
            0.61, segment=[[0, -3.35, -2.65], [0, 3.35, -2.65]], sections=12
        )
    ]
    for sign in (-1, 1):
        block = trimesh.creation.box(extents=(1.34, 0.73, 3))
        block.apply_translation([0, 3.16 * sign, -1.47])
        parts.append(block)
    mesh = trimesh.util.concatenate(parts)
    color = np.vstack(
        [
            np.tile(c, (len(p.vertices), 1))
            for p, c in zip(
                parts, [[0.23, 0.084, 0.029], [0.27, 0.24, 0.20], [0.27, 0.24, 0.20]]
            )
        ]
    )
    count = len(a.get(attrs["POSITION"]))
    for index, key, extra in (
        (disk["indices"], "indices", (mesh.faces + count).reshape(-1, 1)),
        (attrs["POSITION"], "POSITION", mesh.vertices / px),
        (attrs["NORMAL"], "NORMAL", mesh.vertex_normals),
        (attrs["COLOR_0"], "COLOR_0", color),
    ):
        old = a.get(index)
        joined = np.vstack([old, extra]).astype(old.dtype)
        data.extend(bytes(-len(data) % 4))
        acc = doc["accessors"][index]
        acc.update(bufferView=len(doc["bufferViews"]), count=len(joined), byteOffset=0)
        if key == "POSITION" or "min" in acc or "max" in acc:
            acc.update(min=joined.min(0).tolist(), max=joined.max(0).tolist())
        doc["bufferViews"].append(
            dict(buffer=0, byteOffset=len(data), byteLength=joined.nbytes)
        )
        data.extend(joined.tobytes())


def seat(a, bank, tr, px, grips, masks):
    """Return contact drift and adjust prop transforms to the fitted hands."""
    world = world_matrices(a, tr)
    shifts = np.zeros(len(world))
    tilts = np.zeros(len(world))
    markers = {}
    for side, (_, offset, direction) in grips.items():
        hand = world[:, a.names[side + "Hand"]]
        R = hand[:, :3, :3] / np.linalg.norm(hand[:, :3, :3], axis=1, keepdims=True)
        markers[side] = (hand[:, :3, 3] * px + R @ offset, R @ direction)

    def move(prop, active, point, axis):
        if not active.any():
            return
        pos = tr[prop, "translation"].copy()
        q = tr[prop, "rotation"].copy()
        before = Rotation.from_quat(q)
        delta = turn(before.as_matrix()[:, :, 1], axis)
        rot = Rotation.from_rotvec(delta) * before
        if prop == "Shield":
            point = point + rot.as_matrix()[:, :, 2] * 2.65
        shifts[active] = np.maximum(shifts[active], norm(pos * px - point)[active, 0])
        tilts[active] = np.maximum(tilts[active], norm(delta)[active, 0])
        pos[active] = point[active] / px
        q[active] = rot.as_quat()[active]
        tr[prop, "translation"] = pos
        tr[prop, "rotation"] = q

    if bank == "Trainer":
        for side, prop in (("Right", "Sword"), ("Left", "Shield")):
            move(prop, masks[side], *markers[side])
    else:
        right, left = masks["Right"], masks["Left"]
        if not (right | left).any():
            return shifts, tilts
        both = right & left
        r, x = markers["Right"]
        l, y = markers["Left"]
        axis = np.where(right[:, None], x, y)
        axis[both] = unit(r[both] - l[both])
        p = tr["Axe", "translation"] * px
        center = np.where(right[:, None], r, l)
        station = ((center - p) * axis).sum(1, keepdims=True)
        lower = np.where(both[:, None], norm(r - l) - 6.8, -6.8)
        move("Axe", right | left, center - axis * np.clip(station, lower, 14.4), axis)
    return shifts, tilts


def release(a, tr, clip, px):
    # After dropping the equipment, open fingers must no longer cross
    # through the other palm. Widen the gap by pivoting the lower arm.
    w = world_matrices(a, tr)
    count = len(w)
    start = 0 if clip["name"] == "BeingTied" else 2
    for side, sign in (("Right", -1), ("Left", 1)):
        parent = w[:, a.names[side + "Arm"], :3, :3]
        wrist = w[:, a.names[side + "Hand"], :3, 3]
        elbow = w[:, a.names[side + "ForeArm"], :3, 3]
        delta = wrist - elbow
        shift = sign * np.array([3.8, 0, 0]) / px
        change = turn(unit(delta), unit(delta + shift))
        change[:start] = 0
        key = side + "ForeArm", "rotation"
        rot = Rotation.from_rotvec(change).as_matrix()
        values = Rotation.from_matrix(
            np.linalg.solve(parent, rot @ parent)
            @ Rotation.from_quat(tr[key]).as_matrix()
        )
        tr[key] = validate(
            values.as_quat(), "rotation", count - 1, clip["extras"]["loop"]
        )


def build(path, output):
    path, output = Path(path), Path(output)
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in ("Trainer", "Scatlock"):
        raise ValueError(path)
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    hands = rig(a, d, data, px, bank, GRIPS)
    if bank == "Trainer":
        handle(a, d, data, px)
    traces = []
    worlds = []
    spans = []
    base = 0
    for clip in d["animations"]:
        t, tr, _ = read(a, clip)
        if len(t) != len(clip["extras"]["frames"]) + 1:
            raise ValueError("Expected native bank")
        if bank == "Trainer" and "Ladder" in clip["name"]:
            # The buckler moves with the raised left arm on the ladder.
            # Its face points sideways to leave room for the rung.
            W = world_matrices(a, tr)
            wrist = W[:, a.names["LeftHand"], :3, 3]
            q = Rotation.from_rotvec([0, 1.04, 0])
            tr["Shield", "rotation"] = np.tile(q.as_quat(), (len(t), 1))
            tr["Shield", "translation"] = wrist + np.array([2.35, 0.2, 2.95]) / px
        traces.append(tr)
        worlds.append(world_matrices(a, tr))
        spans.append(np.arange(len(t)) + base)
        base += len(t)
    w = np.concatenate(worlds)
    # Separate adjacent clips so the wrist solver couples only consecutive keys.
    clock = np.concatenate([idx + i for i, idx in enumerate(spans)])
    held = roles(a, bank, w, px)
    for side, grip in hands.items():
        delta = solve_arm(a, side, w, px, grip, held[side], clock)
        for tr, idx, clip in zip(traces, spans, d["animations"], strict=True):
            on = held[side][0][idx]
            if not on.any():
                continue
            loop = clip["extras"]["loop"]
            for name, q in delta.items():
                key = (name, "rotation")
                rot = Rotation.from_quat(tr[key]) * Rotation.from_rotvec(q[idx])
                tr[key] = validate(rot.as_quat(), "rotation", len(idx) - 1, loop)
            balance(a, tr, side, loop)
            for node, bend in grip[0]:
                q = Rotation.from_rotvec(on[:, None] * bend).as_quat()
                tr[node, "rotation"] = validate(q, "rotation", len(idx) - 1, loop)
    for tr, idx, clip in zip(traces, spans, d["animations"], strict=True):
        if clip["name"] in ("DyingUpright", "DyingSword", "BeingTied"):
            release(a, tr, clip, px)
        seat(a, bank, tr, px, hands, {s: held[s][0][idx] for s in hands})
        for (node, kind), v in tr.items():
            if isinstance(node, str):
                if node in ("Shield", "Sword", "Axe") and kind in (
                    "rotation",
                    "translation",
                ):
                    v = validate(v, kind, len(idx) - 1, clip["extras"]["loop"])
                elif not node.endswith(("Shoulder", "Arm", "Hand")):
                    continue
                node = a.names[node]
            append_track(d, data, clip, (node, kind), v)
    save(output, d, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    build(**vars(p.parse_args()))

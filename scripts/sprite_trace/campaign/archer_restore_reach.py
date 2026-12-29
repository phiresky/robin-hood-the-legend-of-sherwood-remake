"""Refit the shared Archer's bow, string and arm reach for close-ups.

Use after archer_restore.build. The default mesh is for full-scale playback.
With --sprite keep the thicker limbs and string for native-scale coverage.
Both modes trace the same arm, string and arrow paths at unchanged key times.
"""

import argparse
from pathlib import Path

import numpy as np
from archer_contacts import LEAN, LOAD, SHOT, SOURCES, UNLOAD, UP, arrow_rest
from archer_playback import correct
from archer_restore_wood import replace
from carryfit import subset
from guard_restore_ik import arm, corrections, exp, skew
from halberd import prop_scale
from reconstruct_bow import _axes
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def reach(anchors, shift):
    # Three fixed-length segments from collar to wrist. Minimize the turn at
    # each segment independently and leave wrist orientation in world space.
    # Limit the linearized solve to the two-pixel neighborhood it was fitted
    # for. A large unreachable offset otherwise oscillates at full extension.
    shift = shift / np.maximum(1, np.linalg.norm(shift, axis=1, keepdims=True) / 2)
    segments = np.diff(anchors, axis=1)
    turns = np.zeros_like(segments)
    for _ in range(6):
        moved = (exp(turns) @ segments[..., None])[..., 0]
        error = shift - (moved - segments).sum(1)
        jac = -skew(moved).transpose(0, 2, 1, 3).reshape(len(shift), 3, 9)
        current = turns.reshape(len(shift), 9, 1)
        target = error[..., None] + jac @ current
        step = np.linalg.solve(jac @ jac.transpose(0, 2, 1) + 9 * np.eye(3), target)
        candidate = (jac.transpose(0, 2, 1) @ step).reshape(turns.shape)
        turns = 0.3 * turns + 0.7 * candidate
    return exp(turns)


# One offset per unique referenced pose. Values are in native sprite pixels.
# The shared loading, aiming and release keys must all agree.
POSES = {
    SHOT: [
        ([-0.04, 0.16, 0.69], 1.2),
        ([-0.1, 0.1, 0.76], 0.96),
        ([-0.15, 0, 0.93], 0.41),
        ([0, 0, 0], 0),
    ],
    SHOT + "Up": [
        ([-0.29, 0.86, 1.66], 0.57),
        ([-0.12, 0.33, 0.79], 0.33),
        ([-0.06, 0.1, 0.2], 0.15),
        ([0, 0, 0], 0),
    ],
    SHOT + "LeaningOut": [
        ([0, -0.16, 0.33], 0.28),
        ([-0.22, -0.23, 0.90], 0.17),
        ([0, 0, 0.06], 0),
        ([0, 0, 0], 0),
    ],
    UP: [None, ([-0.32, 0.65, 1.38], 0.79)],
    LEAN: [None, ([-0.19, -0.16, 1.25], 0.70)],
}


def offsets(name, steps):
    keys = []
    for src, k in SOURCES[name]:
        if src == LOAD:
            keys.append([0, 0, 0, 0])
        else:
            left, right = POSES[src][k]
            keys.append([*left, right])
    t = np.arange((len(keys) - 1) * steps + 1) / steps
    if name.startswith(SHOT + "LeaningOut"):
        t[:steps] = t[:steps] ** 4
    return np.column_stack(
        [np.interp(t, np.arange(len(keys)), col) for col in np.array(keys).T]
    )


def motion(a, clip, px):
    name = clip["name"]
    tr = {
        (a.nodes[ch["target"]["node"]].name, ch["target"]["path"]): a.get(
            clip["samplers"][ch["sampler"]]["output"]
        ).astype(float)
        for ch in clip["channels"]
    }
    n = len(next(iter(tr.values()))) - 1
    steps = max(1, (n - 1) // max(1, len(SOURCES[name]) - 1))
    path = offsets(name, steps)
    if len(path) != n:
        raise ValueError(f"Unexpected playback cadence in {name}")
    w = world_matrices(a, tr)[:-1]
    changed = set()
    for side in ("Left", "Right"):
        nodes, anchors, bases, _ = arm(a, side, w, px)
        shift = path[:, :3] if side == "Left" else path[:, 3, None] * [0, 1, 0]
        pose = bases.copy()
        pose[:, :3] = reach(anchors, shift) @ bases[:, :3]
        for node, delta in corrections(nodes, bases, pose):
            key = (a.nodes[node].name, "rotation")
            tr[key][:n] = (
                Rotation.from_quat(tr[key][:n]) * Rotation.from_rotvec(delta)
            ).as_quat()
            changed.add(key)
    # The arm is already near straight at full draw. Slide the shoulder
    # girdle forward for the last few centimeters instead of extending bones.
    shoulder = a.names["LeftShoulder"]
    spine = next(i for i, node in enumerate(a.nodes) if shoulder in node.children)
    moved = world_matrices(a, tr)[:-1]
    hand = a.names["LeftHand"]
    error = path[:, :3] / px - (moved[:, hand, :3, 3] - w[:, hand, :3, 3])
    shift = error / np.maximum(
        1, np.linalg.norm(error, axis=1, keepdims=True) * px / 1.05
    )
    key = ("LeftShoulder", "translation")
    if key in tr:
        raise ValueError("Unexpected shoulder translation")
    tr[key] = np.tile(a.nodes[shoulder].translation, (n + 1, 1))
    tr[key][:n] += np.linalg.solve(w[:, spine, :3, :3], shift[..., None])[..., 0]
    changed.add(key)
    new = world_matrices(a, tr)[:-1]
    if name.startswith(SHOT):
        # Rotate the flight path and projectile together about the nock.
        grip = new[0, a.names["LeftGrasp"], :3, 3]
        b = new[0, a.names["Bow"], :3, :3]
        draw = new[0, a.names["RightGrasp"], :3, 3]
        target = grip + b @ arrow_rest(name, 0, a.names) / px
        old = tr["Arrow", "translation"]
        q = Rotation.from_quat(_axes(target - draw, b[:, 1]))
        rot = q * Rotation.from_quat(tr["Arrow", "rotation"][0]).inv()
        old[:n] = draw + rot.apply(old[:n] - old[0])
        tr["Arrow", "rotation"][:n] = q.as_quat()
    for i in np.flatnonzero(path.any(1)):
        correct(name, tr, new[i], a.names, i, steps, px)
    if name in (LOAD, UNLOAD):
        # The longer arrowhead must sweep around the riser as the shaft is
        # laid on the rest. Reverse the same arc when unloading.
        start = (2 if name == LOAD else 1) * steps
        idx = start + np.arange(1, steps)
        angle = 0.105 * np.sin(np.pi * np.arange(1, steps) / steps)
        up = new[idx, a.names["Bow"], :3, 1]
        q = tr["Arrow", "rotation"]
        q[idx] = (
            Rotation.from_rotvec(up * angle[:, None]) * Rotation.from_quat(q[idx])
        ).as_quat()
    for key, values in tr.items():
        if (
            key in changed
            or key[0] in ("Upper string", "Lower string")
            or (key[0] == "Arrow" and key[1] != "scale")
            or key == ("Bow", "translation")
        ):
            yield (
                (a.names[key[0]], key[1]),
                validate(values, key[1], n, clip["extras"]["loop"]),
            )


def build(src, dst, *, sprite=False):
    if src.resolve() == dst.resolve():
        raise ValueError("Provide a separate output")
    a, doc = subset(src, ())
    if not {"LeftCurlThumb1", "RightCurlThumb1", "Arrow", "Bow"} <= a.names.keys():
        raise ValueError("Restore the fitted Archer hands first")
    data = bytearray(a.data)
    replace(a, doc, data, sprite=sprite)
    px = prop_scale(a, "Archer00")
    for clip in doc["animations"]:
        if clip["name"] in SOURCES:
            for key, values in motion(a, clip, px):
                append_track(doc, data, clip, key, values)
    save(dst, doc, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument(
        "--sprite",
        action="store_true",
        help="Keep the thick bow and string for native-scale rasterization",
    )
    args = p.parse_args()
    build(args.src, args.dst, sprite=args.sprite)

"""Reconstruct Scatlock's one-handed gestures and Trainer's lift and ladder poses."""

import argparse
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from carryfit import subset
from cast_export import game_keys
from duelist_grips import GRIPS, seat, solve_arm
from duelist_playback import separate
from guard_restore_ik import unit
from guard_restore_playback import insert
from halberd import prop_scale
from hand_intersections import HandSurfaces
from john_restore_playback import balance, read, sample
from repair_cast import append_track, save, validate
from restore_outlaws import geometry
from stock_playback import world_matrices

# Marker positions in native world pixels. Scatlock extends the free left hand
# to point. The two middle hit frames share the same one-handed impact pose.
POINT = (
    ((-13, 34, 8), (-0.69, 0.64, -0.42), (11, 24, 19)),
    ((-13, 34, 8), (-0.69, 0.64, -0.42), (8, 35, 27)),
    ((-13, 34, 8), (-0.69, 0.64, -0.42), (4, 44, 32)),
)
HIT = (
    ((-14, 35, 6), (-0.55, 0.69, -0.55), (5, 30, 15)),
    ((-18, 32, -7), (0.07, 0.69, -0.74), (-2, 29, 12)),
    ((1, 41, 33), (0.76, 0.64, -0.08), (12, 30, 15)),
    ((-10, 38, 24), (0.2, 0.96, -0.18), (11, 30, 16)),
    ((-10, 34, 5), (-0.47, 0.73, -0.49), (5, 30, 17)),
)

# Each row contains the right palm, blade axis, buckler center and normal.
LITTLE = (
    ((-31, 18, 0), (0.24, 0.74, 0.62), (-14, 21, 2), (0.5, 0.8, 0.25)),
    ((-21, 39, 9), (0.31, -0.36, 0.88), (-8, 46, -2), (0.35, 0.8, -0.4)),
    ((-10, 33, 24), (0.89, -0.22, 0.41), (6, 34, 23), (0.6, 0.05, 0.79)),
    ((-10, 29, 20), (0.79, -0.35, 0.49), (7, 31, 16), (0.78, -0.2, 0.6)),
    ((-11, 34, 14), (0.23, -0.52, 0.83), (0, 31, 19), (0.35, -0.3, 0.88)),
)
PEASANT = (
    ((-13, 31, 11), (0.37, -0.7, 0.58), (-10, 22, -11), (0.8, -0.4, -0.44)),
    ((10, 27, 13), (0.89, -0.3, -0.27), (12, 23, 2), (0.84, -0.3, -0.4)),
    ((6, 31, 16), (0.27, -0.45, -0.85), (9, 29, -4), (0.85, -0.3, -0.4)),
)
DOWN = (
    ((-13, 28, 2), (0.11, 0.18, 0.98), (9, 29, 11), (0.66, 0, 0.75)),
    ((-13, 24, 3), (0.11, 0.15, 0.98), (9, 26, 13), (0.55, 0, 0.83)),
    ((-13, 20, 6), (0.16, 0.15, 0.98), (7, 23, 16), (0.47, 0.1, 0.84)),
    ((-13, 16, 7), (0.22, 0.14, 0.95), (7, 20, 17), (0.5, 0.2, 0.85)),
    ((-12, 14, 9), (0.61, 0.17, 0.77), (16, 14, 11), (0.9, -0.36, 0.1)),
    ((-11, 13, 10), (0.62, 0.16, 0.76), (16, 13, 11), (0.91, -0.36, 0.1)),
    ((-11, 12, 8), (0.65, 0.15, 0.74), (17, 12, 10), (0.88, -0.43, 0.2)),
    ((-8, 10, 7), (0.9, 0.08, 0.41), (10, 12, 12), (0.45, -0.25, 0.84)),
    ((-8, 19, 7), (0.8, 0.21, 0.56), (10, 20, 12), (0.45, -0.25, 0.84)),
    ((-7, 47, 10), (0.14, 0.81, 0.56), (10, 40, 14), (0.6, 0, 0.78)),
)
UP = (DOWN[8], DOWN[7], DOWN[6], DOWN[5], DOWN[4], DOWN[3], DOWN[2], DOWN[1], DOWN[0])


def targets(bank, action):
    if bank == "Scatlock":
        if action == "Pointing":
            return POINT + POINT[::-1]
        if action == "Hitting":
            return HIT[:3] + HIT[2:]
    if bank == "Trainer":
        if action in (
            "TransitionWaitingCrouchedClimbingLadderDown",
            "TransitionWaitingUprightClimbingLadderDownAlerted",
        ):
            return DOWN
        if action in (
            "TransitionClimbingLadderUpWaitingCrouched",
            "TransitionClimbingLadderUpWaitingUprightAlerted",
        ):
            return UP
        for carrier, path in (("LittleJohn", LITTLE), ("PeasantC", PEASANT)):
            if action == "BeingLifted" + carrier:
                return path
            if action == "BeingCarried" + carrier:
                return path[-1:]
            if action == "BeingDropped" + carrier:
                return path[::-1]


def basis(y, z):
    y = unit(y)
    x = unit(np.cross(y, z))
    return Rotation.from_matrix(np.stack([x, y, np.cross(x, y)], axis=2))


def solve(a, bank, clip, tr, rows, px, hands, source):
    action = clip["name"]
    n = len(rows)
    if action == "Hitting":
        for v in tr.values():
            v[2] = v[3]
    w = world_matrices(a, tr)
    right, direction, left = map(np.asarray, list(zip(*rows))[:3])
    grips = {"Right": (right, unit(direction))}
    if bank == "Trainer":
        front = unit(np.asarray([r[3] for r in rows]))
        pole = unit(np.cross(front, np.cross([0, 1, 0], front)))
        grips["Left"] = (left - front * 2.65, pole)
        tr["Shield", "rotation"] = basis(pole, front).as_quat()
        tr["Shield", "translation"] = left / px
        tr["Sword", "rotation"] = basis(
            direction, np.tile([0, -1.0, 0.0], (n, 1))
        ).as_quat()
        tr["Sword", "translation"] = right / px
        for prop in ("Shield", "Sword"):
            tr[prop, "scale"] = np.ones((n, 3))
        for key, val in source.items():
            if "Curl" in key[0]:
                tr[key] = np.tile(val[0], (n, 1))
    else:
        for key in tr:
            if key[0].startswith("LeftCurl"):
                tr[key] = np.tile([0.0, 0.0, 0.0, 1.0], (n, 1))
        bind = a.transforms()
        for k, pos in enumerate(left):
            fitted = arm_pose(
                a,
                w[k],
                bind,
                height(bank) / px,
                "Left",
                pos / px,
                np.array([1.0, -0.3, 0.0]),
            )
            for (bone, kind), m in fitted.items():
                tr[a.nodes[bone].name, kind][k] = Rotation.from_matrix(m).as_quat()
        tr["Axe", "rotation"] = basis(
            direction, np.tile([0.0, 0.0, 1.0], (n, 1))
        ).as_quat()
        tr["Axe", "translation"] = (right - 13.6 * unit(direction)) / px
    for side, (goal, axis) in grips.items():
        changes = solve_arm(
            a, side, w, px, hands[side], (np.ones(n, bool), goal, axis), np.arange(n)
        )
        for name, delta in changes.items():
            key = (name, "rotation")
            tr[key] = (
                Rotation.from_quat(tr[key]) * Rotation.from_rotvec(delta)
            ).as_quat()
    if action in ("Hitting", "Pointing"):
        for v in tr.values():
            v[2] = v[3]
    return set(grips)


def dense(a, bank, t, tr, inter, px, hands, skin, held):
    """Preserve native times and insert samples where the grip drifts between keys."""

    def lock(v):
        moved = separate(a, v, px, skin)
        masks = {s: np.full(len(moved), s in held) for s in hands}
        shift, angle = seat(a, bank, v, px, hands, masks)
        return moved | (shift > 0.075) | (angle > 0.015)

    lock(tr)
    for _ in range(7):
        mid = sample(tr, inter)
        choose = lock(mid)
        if not choose.any():
            break
        t = insert(t, (t[:-1] + t[1:]) * 0.5, choose)
        tr = {k: insert(v, mid[k], choose) for k, v in tr.items()}
    return t, tr


def native(a, d, action):
    clip = next(c for c in d["animations"] if c["name"] == action)
    t, tr, _ = read(a, clip)
    ids = game_keys(clip["extras"], t)
    return {k: v[ids[:-1]] for k, v in tr.items()}


def ladder_ends(a, d, rows, tr, prior):
    # The same sprite poses occur in the standing and ladder animations.
    # Preserve the grip, foot placement and root offset at the joins.
    def take(k, src, j):
        for key, v in tr.items():
            if key in src:
                v[k] = src[key][j]

    stand = native(a, d, "StandingUp")
    if rows is UP:
        take(0, prior, 0)
        take(1, prior, 1)
        take(6, stand, 5)
        take(7, stand, 6)
        take(8, native(a, d, "WaitingUpright"), 0)
    else:
        take(0, native(a, d, "WaitingUpright"), 0)
        take(1, stand, 6)
        take(2, stand, 5)
        take(7, prior, 7)
        take(9, native(a, d, "ClimbingLadderDown"), 0)


def build(path, output):
    bank = path.stem
    if bank not in ("Trainer", "Scatlock") or path.resolve() == output.resolve():
        raise ValueError(
            "Use separate paths and the expected Scatlock.glb or Trainer.glb filename"
        )
    a, d = subset(path, ())
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    skin = HandSurfaces(a)
    hands = {s: (None, *geometry(a, bank, s, GRIPS)) for s in ("Left", "Right")}
    source = read(a, next(c for c in d["animations"] if c["name"] == "WaitingUpright"))[
        1
    ]
    for clip in d["animations"]:
        rows = targets(bank, clip["name"])
        if rows is None:
            continue
        if len(rows) != len(clip["extras"]["frames"]):
            raise ValueError(
                f"{bank} {clip['name']} has an unexpected native frame count"
            )
        t, tr, inter = read(a, clip)
        idx = game_keys(clip["extras"], t)
        tr = {k: v[idx[:-1]].copy() for k, v in tr.items()}
        prior = {k: v.copy() for k, v in tr.items()}
        held = solve(a, bank, clip, tr, rows, px, hands, source)
        if rows is DOWN or rows is UP:
            ladder_ends(a, d, rows, tr, prior)
        tr = {
            k: validate(np.vstack([v, v[-1]]), k[1], len(rows), clip["extras"]["loop"])
            for k, v in tr.items()
        }
        if bank == "Trainer":
            for side in hands:
                balance(a, tr, side, clip["extras"]["loop"])
        inter = {k: inter.get(k, "LINEAR") for k in tr}
        t, tr = dense(a, bank, t[idx], tr, inter, px, hands, skin, held)
        index = len(d["accessors"])
        d["accessors"].append(
            dict(
                bufferView=len(d["bufferViews"]),
                componentType=5126,
                count=len(t),
                type="SCALAR",
                min=[float(t[0])],
                max=[float(t[-1])],
            )
        )
        d["bufferViews"].append(
            dict(buffer=0, byteOffset=len(data), byteLength=t.nbytes)
        )
        data.extend(t.tobytes())
        for s in clip["samplers"]:
            s["input"] = index
        for (node, kind), v in tr.items():
            append_track(d, data, clip, (a.names[node], kind), v.astype("<f4"))
    save(output, d, data)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    build(**vars(p.parse_args()))

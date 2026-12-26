"""Arrow wounds, seated guards and the Merry Man's two-handed lunge."""

from functools import partial

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from repair_ranged import _arm, _bow, _put, basis

# Sprite pixel coordinates from the sixteen views of the hit reaction.
# Each row holds the grip or stock center, muzzle direction and the free hand.
_CROSS = [
    (-8, 30, 6, 0, -2, 10, 9, 31, 6),
    (-15, 29, 3, -4, -5, 8, 7, 32, 8),
    (-14, 26, 3, -4, -1, 9, 5, 34, 10),
    (-15, 29, 3, -4, -5, 8, 7, 32, 8),
    (-8, 30, 6, 0, -2, 10, 9, 31, 6),
    (-11, 28, 8, -2, -3, 9, 5, 36, 9),
    (-10, 27, 12, 0, -4, 9, -1, 39, 14),
    (-9, 27, 15, 0, -3, 9, 2, 43, 16),
    (-9, 27, 13, 0, -4, 9, 1, 36, 13),
    (-1, 30, 8, 6, -3, 8, 6, 31, 12),
    (-7, 29, 9, 2, -1, 10, 3, 29, 14),
    (-9, 30, 8, 0, -1, 10, 0, 29, 13),
]
_ARCHER = [
    (13, 28, 0, -7, 4, 7, -4, 24, 1),
    (12, 26, -6, -3, 1, 9, -6, 25, -5),
    (12, 24, -8, 0, 0, 10, -7, 23, -7),
    (12, 26, -6, -3, 1, 9, -6, 25, -5),
    (13, 28, 0, -7, 4, 7, -4, 24, 1),
    (12, 23, 1, -1, 1, 10, 1, 39, 9),
    (11, 21, 1, -2, -1, 10, 3, 41, 14),
    (12, 22, 2, -4, 0, 9, 2, 40, 17),
    (8, 26, 8, -6, 2, 8, 0, 31, 17),
    (6, 25, 11, -8, 3, 6, -8, 23, 3),
    (2, 25, 15, -9, 4, 3, -14, 31, 4),
    (-1, 25, 14, -9, 4, 2, -11, 39, -5),
    (-1, 25, 14, -9, 3, 1, -9, 40, -6),
]


def legs(actor, tracks, k, world, targets):
    root = world[actor.names["Hips"], :3, :3]
    for side, (goal, pole) in zip(("Left", "Right"), targets):
        high, low, foot = [
            world[actor.names[side + j]] for j in ("UpLeg", "Leg", "Foot")
        ]
        origin = high[:3, 3]
        u = low[:3, 3] - origin
        v = foot[:3, 3] - low[:3, 3]
        a, b = np.linalg.norm(u), np.linalg.norm(v)
        dest = np.array(goal) / 32 - origin
        axis = unit(dest)
        length = np.clip(np.linalg.norm(dest), abs(a - b) + 0.0001, a + b - 0.0001)
        along = (length**2 + a * a - b * b) / (2 * length)
        pole = np.array(pole)
        upper = axis * along + unit(pole - axis * (axis @ pole)) * np.sqrt(
            max(0, a * a - along * along)
        )
        lower = axis * length - upper
        thigh = align(u, upper) @ high[:3, :3]
        shin = align(v, lower) @ low[:3, :3]
        for joint, parent, child in (
            ("UpLeg", root, thigh),
            ("Leg", thigh, shin),
            ("Foot", shin, foot[:3, :3]),
        ):
            tracks[side + joint, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(parent, child)
            ).as_quat()


def repair(bank, action, actor, tracks):
    merry = bank == "MerryManBow"
    cross = bank.startswith("Crossbowman")
    sit = action == "Sitting"
    if merry:
        if action != "StrikingStraightStrongSword":
            return
    elif not (cross or bank.startswith("Archer")) or not (
        sit or action == "ExtractingArrowBow"
    ):
        return
    H = 1.71 if merry else 1.76 if cross else 1.78
    bind = actor.transforms()
    for k in range(len(tracks["Hips", "translation"]) - 1):
        hip = tracks["Hips", "translation"][k]
        if merry:
            if k in (4, 5):
                hip[2] += 24
            if k == 6:
                hip[2] += 14
        elif sit:
            hip[:] = np.array([2, 22, -5] if cross else [0, 6, 1]) * 100 / 32
        else:
            hip[:] = np.array([0, 29 if cross else 30, 0]) * 100 / 32
        world = actor.transforms({a: v[k] for a, v in tracks.items()})
        arm = partial(_arm, actor, tracks, world, bind, H, k)
        if merry:
            # At impact the front foot and both hands travel well forward.
            if k >= 4:
                legs(
                    actor,
                    tracks,
                    k,
                    world,
                    [([3, 5, 1], [0, 0, 1]), ([-3, 5, 26], [0, 0, 1])],
                )
            p = (
                np.array(
                    [
                        (0, 34, 15),
                        (0, 35, 7),
                        (1, 37, 3),
                        (-1, 36, 15),
                        (1, 36, 43),
                        (1, 36, 43),
                        (2, 34, 26),
                    ][k]
                )
                / 32
            )
            R = basis([10, -2, 0], [0, 9, 4])
            off = R[:, 1] * 0.25
            for _ in range(3):
                p = arm("Left", p + off) - off
                p = arm("Right", p - off) + off
            _bow(tracks, k, H, p, R, None)
        elif sit:
            if cross:
                legs(
                    actor,
                    tracks,
                    k,
                    world,
                    [([7, 5, 1], [0, 0, 1]), ([-5, 5, -12], [0, -1, 1])],
                )
                p = arm("Right", np.array([-6, 21, -1]) / 32)
                arm("Left", np.array([8, 24, 3]) / 32)
                _put(tracks, k, "Crossbow", p, basis([-7, 4, 6], [-2, -9, 4]))
            else:
                legs(
                    actor,
                    tracks,
                    k,
                    world,
                    [([3, 4, 22], [0, 1, 0]), ([-8, 4, 15], [-1, 1, 0])],
                )
                arm("Right", np.array([-9, 2, 5]) / 32)
                arm("Left", np.array([3, 15, 11]) / 32)
                _bow(
                    tracks,
                    k,
                    H,
                    np.array([-1, 19, -5]) / 32,
                    basis([7, 7, 0], [-6, 5, -6]),
                    None,
                )
        else:
            legs(
                actor,
                tracks,
                k,
                world,
                [([5, 5, 0], [1, 0, 3]), ([-4, 5, -1], [-1, 0, 3])],
            )
            row = np.array((_CROSS if cross else _ARCHER)[k])
            if cross:
                R = basis([0, 1, 0], row[3:6])
                off = R @ [0, -0.031, -0.06]
                p = arm("Right", row[:3] / 32 + off) - off
                arm("Left", row[6:] / 32)
                _put(tracks, k, "Crossbow", p, R)
            else:
                p = arm("Left", row[:3] / 32)
                arm("Right", row[6:] / 32)
                _bow(tracks, k, H, p, basis(row[3:6], [0.1, -1, 0]), None)

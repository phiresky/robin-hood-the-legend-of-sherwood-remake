"""Fit the stair cycle and running hand exchange after halberd_lean.py."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from guard_bank import solve
from guard_parry import tighten
from guard_turn import grip
from halberd_bank import BANK, checked_fit
from pixel_guard import _snapshot, charge_release
from precision_feet import place_boot, world
from repair_cast import refit
from repair_mounted import _dimensions, _hand

ACTION = "TransitionCharging"


def charge(gpu, c, a, tr, orig, *, bank=BANK):
    spear = bank == "Guard B00"
    if len(c.extras["frames"]) != 10:
        raise ValueError("Unexpected charge length")
    dims = _dimensions(a, bank)
    bind, h, px = dims
    scale = np.linalg.norm(world(a, tr, 0)[a.names["Hips"], :3, 1])
    # Toe locations from dark boot silhouettes in the sixteen views.
    toes = [
        ([-4, 10, -8], [4, 1, -10]),
        ([-4, 7, 5], [4, 2.7, -9]),
        ([-5, 4, 15], [4, 2.7, -8]),
        ([-6, 1, 16], [4, 3.2, -6]),
        ([-6, 1, 11], [4, 3, -3]),
    ] + [([-5, 1, 5], [5, 1, 11])] * 5

    def plant():
        for k in range(10):
            for side, goal in zip(("Right", "Left"), toes[k]):
                direction = None
                if k >= 5:
                    direction = [-2, -2, 5] if side == "Right" else [2, -2, 5]
                elif side == "Left":
                    direction = [1, -5, 2]
                place_boot(a, tr, k, side, goal, px, direction)

    for k in range(10):
        if k == 9:
            tr["Hips", "translation"][k, 1] -= 6 / (px * scale)
        if k == 0:
            tr["Hips", "translation"][k, 1] -= 2 / (px * scale)
        if k >= 5:
            for key, track in tr.items():
                if key[0].endswith(("Leg", "Foot", "ToeBase")):
                    track[k] = orig[key][8]
        if spear:
            offsets = [
                (-6, 10),
                (-6, 10),
                (-6, 6),
                (-6, 6),
                (-9, 9),
                (-13, 1),
                (-23, -8),
                (-23, -8),
                (-23, -8),
                (-15, 0),
            ]
        else:
            offsets = [
                (7, -14),
                (7, -14),
                (2, -9),
                (-3, 6),
                (-9, 8),
                (-12, 8),
                (-20, -2),
                (-24, -8),
                (-24, -8),
                (-12, 6),
            ]
        right, left = offsets[k]
        grip(a, tr, k, dims, right, left)
        if spear and k in (2, 3):
            _hand(
                a,
                bind,
                world(a, tr, k),
                h,
                tr,
                k,
                "Right",
                np.array([-13, 35, 18]) / px,
            )
        elif not spear and k == 2:
            _hand(
                a, bind, world(a, tr, k), h, tr, k, "Left", np.array([-4, 32, 18]) / px
            )
    plant()
    for count in (18, 19, 14):
        solve(gpu, bank, c, a, tr, count)
        tr["Hips", "translation"][9, 1] += (
            (25 if spear else 27) / px - world(a, tr, 9)[a.names["Hips"], 1, 3]
        ) / scale
        tr["Hips", "translation"][0, 1] += (
            (30 if spear else 32) / px - world(a, tr, 0)[a.names["Hips"], 1, 3]
        ) / scale
        plant()
        for k in range(10):
            for key, track in tr.items():
                if not spear and key[0] == "Pole":
                    track[k] = orig[key][k]
            for _ in range(5):
                sides = (
                    ("Left",)
                    if spear and k in (2, 3)
                    else ("Right",) if not spear and k == 2 else ("Right", "Left")
                )
                tighten(a, tr, k, px, sides)
    # These two source keys have identical pixels and anchors.
    for v in tr.values():
        v[8] = v[7]

    # Positive shaft offsets run toward the blade. Keep the leading hand
    # on the correct side even when both wrists are close to the pole.
    for k in (0, 1, 3, 4, 5, 6, 7, 8, 9):
        if spear and k == 3:
            continue
        m = world(a, tr, k)
        axis = R.from_quat(tr["Pole", "rotation"][k]).as_matrix()[:, 1]
        separation = (
            (m[a.names["RightHand"], :3, 3] - m[a.names["LeftHand"], :3, 3]) @ axis * px
        )
        if separation * (1 if not spear and k < 2 else -1) < 4:
            raise ValueError(f"Incorrect hand order on key {k}")


STAIRS = "WalkingStairsAlerted"
# Toe targets and boot directions from the sixteen silhouettes. Mirror
# the step half a cycle later for the other foot.
TOES = [
    (8, 3, -4),
    (7, 3, -1),
    (6, 3, 2),
    (5, 3, 6),
    (5, 3.2, 12),
    (5, 1.8, 9),
    (5, 1, 6),
    (5, 1, 2),
    (5, 1, -1),
    (5, 1.3, -4),
    (5, 2.8, -5),
    (8, 3.8, -8),
]
PITCH = [
    (3, -4, 2),
    (3, -3, 3),
    (2, -2, 4),
    (1, -2, 5),
    (1, -2, 5),
    (2, -2, 5),
    (2, -2, 5),
    (2, -2, 5),
    (2, -2, 5),
    (2, -2, 5),
    (2, -4, 3),
    (3, -5, 2),
]


SPEAR_TOES = [(7, 3, -6), (6, 3, -2), (5, 3, 1), *TOES[3:11], (7, 4, -9)]


def stairs(gpu, c, a, tr, orig, *, bank=BANK):
    targets = SPEAR_TOES if bank == "Guard B00" else TOES
    if len(c.extras["frames"]) != 12 or not c.extras["loop"]:
        raise ValueError("Unexpected stair cycle")
    px = _dimensions(a, bank)[2]

    def plant(aim=True):
        for k in range(12):
            for side, sign in (("Right", -1), ("Left", 1)):
                phase = (k + (6 if sign > 0 else 0)) % 12
                x, y, z = targets[phase]
                dx, dy, dz = PITCH[phase]
                place_boot(
                    a,
                    tr,
                    k,
                    side,
                    [sign * x, y, z],
                    px,
                    [sign * dx, dy, dz] if aim else None,
                )

    plant()
    for _ in range(2):
        solve(gpu, bank, c, a, tr, 12)
        plant()
        for k in range(12):
            for key, track in tr.items():
                if bank == BANK and key[0] == "Pole":
                    track[k] = orig[key][k]
            for _step in range(5):
                tighten(a, tr, k, px)
    # Average around the loop on the same quaternion hemisphere, then
    # restore the contacts without undoing the ankle smoothing.
    for side in ("Right", "Left"):
        for joint in ("Foot", "Leg", "UpLeg"):
            q = tr[side + joint, "rotation"][:12]
            adj = [np.roll(q, j, axis=0) for j in (-1, 1)]
            mean = 3 * q + sum(v * np.sign((v * q).sum(1, keepdims=True)) for v in adj)
            q[:] = mean / np.linalg.norm(mean, axis=1, keepdims=True)
    plant(False)


def fit(src, dst, gpu):
    def apply(bank, c, a, tr, orig):
        {ACTION: charge, STAIRS: stairs}[c.name](gpu, c, a, tr, orig)

    refit(src, dst, only={ACTION, STAIRS}, hook=apply)
    _, spans, _, _, props, *_ = _snapshot(dst, BANK)
    shown, gaps, _, _ = props["Pole"]
    if not charge_release(shown[spans[ACTION]], gaps[spans[ACTION]]):
        raise ValueError("Lost grip during the charge")


def run(src, out, root):
    checked_fit(src, out, root, fit)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))

    args = p.parse_args()
    run(args.src, args.out, args.root)

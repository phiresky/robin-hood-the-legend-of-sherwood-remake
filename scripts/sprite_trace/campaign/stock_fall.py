"""Fit the crossbow and supporting hands during falls and wall leans."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from crossbow_recovery import _world
from passenger_gear import reach_arm
from reconstruct_bow import _crossbow, _initialize
from refine_ranged import _grasp
from repair_cast import refit

# Native center, direction to the stirrup, and oriented limb axis.
# Disambiguate symmetrical limb tips by continuity on adjacent keys.
PATH = (
    ((-2.24, 29.88, 13.52), (0.531, 0.045, 0.846), (0.800, -0.355, -0.483)),
    ((-4.69, 35.51, 12.12), (0.396, 0.491, 0.776), (0.751, -0.660, 0.035)),
    ((-7.62, 38.80, 8.95), (0.215, 0.836, 0.505), (0.625, -0.515, 0.587)),
    ((-10.42, 31.45, 7.03), (0.071, 0.888, 0.454), (0.536, -0.418, 0.733)),
    ((-9.60, 17.99, 0.60), (0.455, 0.875, 0.164), (0.324, -0.334, 0.885)),
    ((-8.35, 10.76, -5.00), (0.724, 0.656, -0.213), (0.253, 0.034, 0.967)),
    ((-6.70, 7.24, -5.40), (0.885, 0.427, -0.185), (0.192, 0.028, 0.981)),
    ((4.29, 8.29, -8.56), (-0.304, 0.073, 0.950), (0.943, 0.165, 0.290)),
)
ACTIONS = (
    {"FallingBack" + a for a in ("Upright", "Bow", "Sword")}
    | {
        s + a
        for s in ("BeingUnconscious", "BeingDeadFallenBack")
        for a in ("", "Bow", "Sword")
    }
    | {"BeingTied"}
)


# The two transition clips run the same poses in reverse. The lean
# repeats the middle keys on its return. Keep the limb axis continuous.
LEAN_PATH = (
    ((-11.69, 22.72, 9.56), (-0.448, -0.700, 0.556), (0.848, -0.137, 0.511)),
    ((-9.57, 24.30, 11.13), (-0.115, -0.550, 0.827), (0.991, -0.012, 0.130)),
    ((-5.42, 25.55, 10.03), (0.291, -0.193, 0.937), (0.957, 0.054, -0.287)),
    ((-1.38, 29.84, 7.30), (0.735, -0.180, 0.653), (0.676, 0.122, -0.727)),
    ((-11.86, 22.32, 3.53), (-0.653, -0.754, 0.072), (0.491, -0.348, 0.799)),
    ((-11.94, 22.23, 3.60), (-0.641, -0.764, 0.072), (0.496, -0.341, 0.799)),
    ((-11.78, 22.14, 3.45), (-0.650, -0.755, 0.084), (0.497, -0.340, 0.798)),
    ((-11.76, 22.07, 3.51), (-0.654, -0.753, 0.078), (0.495, -0.347, 0.796)),
)
LEAN_KEYS = {
    "TransitionLeaningOutWaitingAlerted": (0, 1, 2, 3),
    "TransitionWaitingAlertedLeaningOut": (3, 2, 1, 0),
    "LeaningOut": (4, 5, 6, 7, 6, 5),
}


def pose(i, path=PATH):
    p, z, x = path[i]
    z = unit(np.array(z))
    y = unit(np.cross(z, x))
    return np.array(p), np.column_stack([np.cross(y, z), y, z])


# The stock is already tracked in the forward fall. The last two poses
# need explicit elbow poles as both arms fold near the ground.
FORWARD = {
    s + a
    for s, suffixes in (
        ("Dying", ("Upright", "Bow", "Sword")),
        ("BeingDead", ("", "Bow", "Sword")),
    )
    for a in suffixes
}


def forward(bank, clip, actor, tr, original):
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    n = len(clip.extras["frames"])
    if n != (8 if clip.name.startswith("Dying") else 1):
        raise ValueError(clip.name)
    for k in range(max(n - 2, 0), n):
        last = k == n - 1
        world = _world(actor, tr, k)
        rot = Rotation.from_quat(tr["Crossbow", "rotation"][k]).as_matrix()
        center = tr["Crossbow", "translation"][k]
        target = center + ((-3.8 if last else -5.6) * rot[:, 2] + 0.2 * rot[:, 1]) / px
        pole = unit(np.array([-7.0, -4.0, 8.0 if last else 0.0]))
        reach_arm(
            actor, tr, k, world, actor.transforms(), size, "Right", target, pole=pole
        )
        target = np.array([18.0, 1.7, 21.0] if last else [17.0, 2.8, 20.5]) / px
        reach_arm(
            actor,
            tr,
            k,
            world,
            actor.transforms(),
            size,
            "Left",
            target,
            pole=unit(np.array([5.0, -7.0, -3.0])),
        )


def fit(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman"):
        raise ValueError(bank)
    if clip.name in FORWARD:
        return forward(bank, clip, actor, tr, original)
    tied = clip.name == "BeingTied"
    n = len(clip.extras["frames"])
    lean = clip.name in LEAN_KEYS
    keys = (
        LEAN_KEYS[clip.name]
        if lean
        else (range(7) if clip.name.startswith("FallingBack") else [7 if tied else 6])
    )
    if len(keys) != n:
        raise ValueError(clip.name)
    _initialize(tr, "Crossbow", n)
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    bind = actor.transforms()
    for k, i in enumerate(keys):
        center, rot = pose(i, LEAN_PATH if lean else PATH)
        center /= px
        if not tied:
            world = _world(actor, tr, k)
            right = -4.5 if lean and i >= 4 else -2.8
            offsets = {"Right": (right * rot[:, 2] - 0.7 * rot[:, 1]) / px}
            if i == (3 if lean else 0):
                offsets["Left"] = (4.5 * rot[:, 2] - 0.7 * rot[:, 1]) / px
            for _ in range(6):
                for side, offset in offsets.items():
                    center = _grasp(actor, world, side, center + offset) - offset
            for side, offset in offsets.items():
                # A fixed bend direction avoids an elbow flip when the
                # stirrup swings down past the wall.
                pole = (
                    unit(np.array([-5.0, -8.0, -6.0]))
                    if lean and side == "Right"
                    else None
                )
                reach_arm(
                    actor, tr, k, world, bind, size, side, center + offset, pole=pole
                )
        tr["Crossbow", "translation"][k] = center
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
        tr["Crossbow", "scale"][k] = 0.924
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    group = p.add_mutually_exclusive_group()
    group.add_argument(
        "--forward",
        action="store_true",
        help="Restore the landing grip in the forward fall and the matching static poses",
    )
    group.add_argument(
        "--lean",
        action="store_true",
        help="Fit the wall lean and both transitions instead of backward falls",
    )
    a = p.parse_args()
    if a.src.resolve() == (a.out / a.src.name).resolve():
        p.error("Use a separate output directory")
    a.out.mkdir(parents=True, exist_ok=True)
    refit(
        a.src,
        a.out / a.src.name,
        only=set(LEAN_KEYS) if a.lean else FORWARD if a.forward else ACTIONS,
        isolated=True,
        hook=fit,
    )

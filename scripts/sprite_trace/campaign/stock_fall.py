"""Keep the crossbow in the right hand through a backward fall and its resting pose."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height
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


def pose(i):
    p, z, x = PATH[i]
    z = unit(np.array(z))
    y = unit(np.cross(z, x))
    return np.array(p), np.column_stack([np.cross(y, z), y, z])


def fit(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman"):
        raise ValueError(bank)
    tied = clip.name == "BeingTied"
    n = len(clip.extras["frames"])
    keys = range(7) if clip.name.startswith("FallingBack") else [7 if tied else 6]
    if len(keys) != n:
        raise ValueError(clip.name)
    _initialize(tr, "Crossbow", n)
    size = np.ptp(actor.v[:, 1])
    px = height(bank) / size
    bind = actor.transforms()
    for k, i in enumerate(keys):
        center, rot = pose(i)
        center /= px
        if not tied:
            world = _world(actor, tr, k)
            offsets = {"Right": (-2.8 * rot[:, 2] - 0.7 * rot[:, 1]) / px}
            if i == 0:
                offsets["Left"] = (4.5 * rot[:, 2] - 0.7 * rot[:, 1]) / px
            for _ in range(6):
                for side, offset in offsets.items():
                    center = _grasp(actor, world, side, center + offset) - offset
            for side, offset in offsets.items():
                reach_arm(actor, tr, k, world, bind, size, side, center + offset)
        tr["Crossbow", "translation"][k] = center
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
        tr["Crossbow", "scale"][k] = 0.924
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    refit(a.src, a.out / a.src.name, only=ACTIONS, isolated=True, hook=fit)

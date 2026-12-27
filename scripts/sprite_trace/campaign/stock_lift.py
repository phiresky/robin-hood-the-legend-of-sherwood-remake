"""Restore the crossbow in the three Peasant C passenger clips."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose, unit
from batches import height, reference_height
from crossbow_recovery import _world
from inverse_lift import ACTIONS, CARRY, DROP, LIFT
from reconstruct_bow import _crossbow, _initialize
from repair_cast import refit

# Native pixels from the sixteen headings. The last two vectors describe
# the rail direction toward the stirrup and the axis through the limb tips.
TRACE = (
    ((-26.70, 27.26, 12.28), (0.22, -0.94, 0.26), (0.895, 0.301, 0.329)),
    ((9.4, 26.49, 14.55), (0.407, -0.838, -0.362), (0.577, 0.544, -0.610)),
    ((6.0, 31.0, 11.37), (0.337, -0.748, -0.572), (0.721, 0.595, -0.354)),
)
# Offsets in pixels, rail rotation vector and elbow swivel in radians.
# Fitted on 12 headings and checked on the four cardinal headings.
TUNE = (
    ((0.5, -1.5, 0), (0, 0, -0.083), 0.55),
    ((-0.5, 0, -0.25), (-0.10375, -0.02075, 0.02075), 0.25),
    ((-1, 2.25, 0), (-0.083, -0.06225, 0.02075), -0.48),
)
KEYS = {LIFT: (0, 1, 2), CARRY: (2,), DROP: (2, 1, 0)}


def pose(i):
    center, direction, limb = TRACE[i]
    z = unit(np.array(direction))
    y = unit(np.cross(z, limb))
    offset, twist, _ = TUNE[i]
    return np.array(center) + offset, Rotation.from_rotvec(
        twist
    ).as_matrix() @ np.column_stack([np.cross(y, z), y, z])


def fit(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman"):
        raise ValueError(bank)
    keys = KEYS[clip.name]
    n = len(clip.extras["frames"])
    if n != len(keys):
        raise ValueError(clip.name)
    _initialize(tr, "Crossbow", n)
    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    bind = actor.transforms()
    for k, i in enumerate(keys):
        center, rot = pose(i)
        world = _world(actor, tr, k)
        goal = (center - 2.0 * rot[:, 2] - 0.7 * rot[:, 1]) / px
        arm = world[actor.names["RightArm"], :3, 3]
        axis = unit(goal - arm)
        pole = Rotation.from_rotvec(axis * TUNE[i][2]).apply(
            [-1, 0, 0.7 if i == 0 else -0.4]
        )
        for (j, kind), matrix in arm_pose(
            actor, world, bind, size, "Right", goal, pole
        ).items():
            tr[actor.nodes[j].name, kind][k] = Rotation.from_matrix(matrix).as_quat()
        fitted = _world(actor, tr, k)
        hand, elbow = [
            fitted[actor.names["Right" + name], :3, 3] for name in ("Hand", "ForeArm")
        ]
        if np.linalg.norm(hand + 0.032 * size * unit(hand - elbow) - goal) * px > 0.4:
            raise ValueError(f"{bank}/{clip.name}: grip out of reach at {k}")
        tr["Crossbow", "scale"][k] = 0.924
        tr["Crossbow", "translation"][k] = center / px
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    refit(a.src, a.out / a.src.name, only=set(ACTIONS), hook=fit, isolated=True)

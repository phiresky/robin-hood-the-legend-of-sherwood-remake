"""Trace the crossbow hand gestures into and out of the alerted stance."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from batches import height, reference_height
from crossbow_recovery import _world
from passenger_gear import reach_arm
from reconstruct_bow import _crossbow
from refine_ranged import _grasp
from repair_cast import refit, tracks_for

# Measured stock center, muzzle direction and limb axis in native pixels.
# Indices identify repeated poses shared by both transitions.
PATH = {
    10: ((-1.34, 29.4, 7.07), (0.729, -0.147, 0.668), (0.683, 0.091, -0.725)),
    11: ((-0.9, 27.56, 7.65), (0.774, -0.070, 0.629), (0.627, 0.22, -0.747)),
    12: ((-1.05, 28.10, 8.32), (0.773, -0.097, 0.627), (0.633, 0.178, -0.753)),
    13: ((-1.27, 29.23, 8.77), (0.783, -0.156, 0.602), (0.621, 0.146, -0.770)),
    14: ((1.20, 28.89, 9.53), (0.836, 0.078, 0.544), (0.507, 0.271, -0.818)),
    15: ((3.96, 28.89, 11.42), (0.832, 0.315, 0.456), (0.324, 0.390, -0.862)),
}
ACTIONS = {
    "TransitionWaitingAlertedWaitingUpright": [4, 8, 9, 10, 11, 12, 13, 10, 0],
    "TransitionWaitingUprightWaitingAlerted": [9, 14, 15, 14, 8, 4],
}
# The left hand supports the stock while the right hand signals.
TARGETS = {11: [-10, 39, 9], 12: [-14, 49, 1], 14: [-10, 31, 6], 15: [-14, 31, 5]}


def pose(i):
    p, z, x = PATH[i]
    z = unit(np.array(z))
    y = unit(np.cross(z, x))
    return np.array(p), np.column_stack([np.cross(y, z), y, z])


def fit(bank, clip, actor, tr, original):
    if not bank.startswith("Crossbowman"):
        raise ValueError(bank)
    n = len(clip.extras["frames"])
    keys = ACTIONS[clip.name]
    if len(keys) != n:
        raise ValueError(clip.name)

    size = reference_height(actor.a.asset.extras, np.ptp(actor.v[:, 1]))
    px = height(bank) / size
    bind = actor.transforms()
    refs = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    for k, i in enumerate(keys):
        # The transition endpoints and partial turns repeat these original
        # sprites exactly. Use the relaxed stance underneath the gesture.
        donor, j = {
            4: ("WaitingAlerted", 0),
            8: ("TransitionEquipBow", 1),
            9: ("TransitionUnequipBow", 2),
        }.get(i, ("WaitingUpright", 0))
        ref = refs[donor]
        for key in tr.keys() & ref.keys():
            tr[key][k] = ref[key][j]
        if i not in PATH:
            continue
        center, rot = pose(i)
        center /= px
        world = _world(actor, tr, k)
        for side, offset in [("Right", -4.5), ("Left", 5.5)]:
            grip = center + (offset * rot[:, 2] - 0.7 * rot[:, 1]) / px
            if side == "Right" and i in TARGETS:
                grip = np.array(TARGETS[i]) / px
            pole = unit(np.array([-6.0 if side == "Right" else 6.0, -8.0, -5.0]))
            reach_arm(
                actor,
                tr,
                k,
                world,
                bind,
                size,
                side,
                _grasp(actor, world, side, grip),
                pole=pole,
            )
        tr["Crossbow", "translation"][k] = center
        tr["Crossbow", "rotation"][k] = Rotation.from_matrix(rot).as_quat()
        tr["Crossbow", "scale"][k] = 0.924
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    if a.src.resolve() == (a.out / a.src.name).resolve():
        p.error("Use a separate output directory")
    a.out.mkdir(parents=True, exist_ok=True)
    refit(
        a.src,
        a.out / a.src.name,
        only=set(ACTIONS),
        isolated=True,
        references=(
            "WaitingUpright",
            "WaitingAlerted",
            "TransitionEquipBow",
            "TransitionUnequipBow",
        ),
        hook=fit,
    )

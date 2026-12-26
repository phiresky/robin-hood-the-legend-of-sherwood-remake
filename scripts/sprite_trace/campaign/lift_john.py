"""Fit guards' polearms and grips to the five poses of Little John's lift."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align
from batches import height
from refine_guards import hull, refine
from repair_guards import observations, set_arm

LIFT = "BeingLiftedLittleJohn"
PHASES = {
    LIFT: (0, 1, 2, 3, 4),
    "BeingCarriedLittleJohn": (4,),
    "BeingDroppedLittleJohn": (4, 3, 2, 1, 0),
}


def select(bank, actions):
    return (
        (
            set(PHASES).intersection(actions)
            if bank.startswith(("Guard A", "Guard B"))
            else set()
        ),
        repair,
        (),
    )


def repair(bank, clip, actor, tracks, original):
    ref = bank[:-2] + "00"
    rows = observations(ref, LIFT)
    large = bank.startswith("Guard A")
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    px = height(bank) / h
    phases = PHASES[clip.name]
    n = len(phases) + 1
    tracks["Pole", "scale"] = np.full(
        (n, 3), (85 / 1.606 if large else 66 / 1.256) / height(bank), dtype="f"
    )
    tracks["Pole", "translation"] = np.zeros((n, 3), dtype="f")
    tracks["Pole", "rotation"] = np.zeros((n, 4), dtype="f")
    for i, k in enumerate(phases):
        center, axis, _, _ = rows[k]
        if not large and not k:
            # At pickup the torso occludes the shaft. Use the exposed
            # endpoints from the front and side views to disambiguate it.
            center = np.array([-9.0, 21.0, -2.0])
            axis = np.array([-50.0, 20.0, -32.0])
            axis /= np.linalg.norm(axis)
        orient = Rotation.from_matrix(align(np.array([0.0, 1.0, 0.0]), axis))
        if large:
            orient *= Rotation.from_euler("y", 90, degrees=True)
        tracks["Pole", "rotation"][i] = orient.as_quat()
        tracks["Pole", "translation"][i] = (center - 5 * axis) / px
        M = actor.transforms({key: v[i] for key, v in tracks.items()})
        for side in ("Right", "Left"):
            start = M[actor.names[side + "Arm"], :3, 3] * px
            goal = center + np.clip((start - center) @ axis, -22, 22) * axis
            set_arm(actor, tracks, i, M, bind, h, side, goal / px)
        target = hull(ref, LIFT, k)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False)
    for path in ("scale", "rotation", "translation"):
        track = tracks["Pole", path]
        track[-1] = track[-2]

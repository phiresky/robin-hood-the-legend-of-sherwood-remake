"""Reconstruct the crossbow charge and the stirrup-assisted loading sequence."""

import numpy as np
from scipy.spatial.transform import Rotation

from refine_ranged import _grasp
from refine_soldiers import distances, fit, world
from refine_staff import apply_pose
from repair_ranged import _arm, _put
from repair_soldiers import catalog
from revisit_nobles import _body

# Center of the stock in sprite pixels, then yaw, elevation and bank
# from the gold limbs and the exposed stirrup in the sixteen projections.
_LOAD = (
    (-7, 26, 10, 0, -23, 18),
    (-5, 23, 9, -18, -54, 7),
    (0, 19, 10, 0, -86, 0),
    (0, 19, 11, 0, -88, 0),
    (-1, 19, 11, 0, -88, 0),
    (-1, 19, 11, 0, -88, 0),
    (-1, 19, 11, 0, -88, 0),
    (-1, 19, 11, 0, -88, 0),
    (-1, 19, 11, 0, -88, 0),
    (1, 19, 11, 0, -82, 0),
    (-2, 22, 12, -25, -46, 0),
    (-5, 25, 13, -12, -23, 0),
    (-5, 25, 13, 0, -22, 0),
    (-6, 25, 12, 14, -24, 0),
    (-7, 30, 12, 0, -13, -9),
    (-7, 35, 12, 0, 0, 0),
)
# The unloading animation reuses nine individual loading frames in reverse.
_UNLOAD = (15, 14, 13, 12, 11, 10, 2, 1, 0)
_CHARGE = (
    (-1, 29, 12, 34, 25, 8),
    (-1, 30, 11, 39, 24, 8),
    (-2, 41, 9, 10, 60, 8),
    (-4, 44, 5, -11, 75, 4),
    (-4, 44, 5, -11, 75, 4),
    (-2, 22, 17, 0, -18, 28),
    (-2, 22, 17, 0, -18, 28),
    (-4, 20, 15, 0, -19, 30),
    (-7, 24, 14, 0, -6, 19),
    (-7, 24, 14, 0, -6, 19),
)
# Hip height, trunk pitch/yaw and ankle elevations and depths.
_STRIDE = (
    (27, 0.49, -0.55, (9, -12), (5, 5)),
    (27, 0.48, -0.55, (10, -14), (5, 2)),
    (27, 0.41, 0.19, (6, -7), (5, 11)),
    (28, 0.37, 0.31, (7, -9), (5, 13)),
    (28, 0.37, 0.31, (7, -9), (5, 13)),
    (24, 0.69, -0.48, (5, 10), (10, -10)),
    (24, 0.69, -0.48, (5, 10), (10, -10)),
    (24, 0.69, -0.48, (5, 9), (12, -12)),
    (25, 0.59, -0.48, (5, 9), (5, -7)),
    (25, 0.59, -0.48, (5, 9), (5, -7)),
)


def select(bank, actions):
    clips = {"TransitionCharging", "TransitionLoadingBow", "TransitionUnloadBow"}
    return (actions & clips if bank.startswith("Crossbowman") else set()), repair, ()


def repair(bank, clip, actor, tracks, original):
    bind = actor.transforms()
    charge = clip.name == "TransitionCharging"
    unload = clip.name == "TransitionUnloadBow"
    key = catalog()[bank]["actions"][clip.name]["id"]
    for k in range(len(clip.extras["frames"])):
        j = _UNLOAD[k] if unload else k
        x, y, z, yaw, pitch, roll = (_CHARGE if charge else _LOAD)[j]
        center = np.array([x, y, z]) / 32
        axes = Rotation.from_euler("YXZ", [yaw, -pitch, roll], degrees=True).as_matrix()
        if charge:
            pose = _STRIDE[j]
        else:
            bend = (
                0.61,
                0.69,
                0.78,
                0.85,
                1.02,
                1.13,
                0.91,
                0.77,
                0.71,
                0.67,
                0.61,
                0.58,
                0.52,
                0.52,
                0.39,
                0.28,
            )[j]
            pose = (25, bend, -0.08 if 2 <= j <= 9 else -0.45, (5, -6), (5, 8))
        m = _body(actor, tracks, k, bind, 32, pose)
        rear, front = -0.172, 0.067
        if not charge and 2 <= j <= 9:
            rear = -0.24
            front = np.interp(j, [2, 5, 8, 9], [-0.04, 0.02, -0.131, -0.095])
        offsets = [
            (side, axes @ [0, -0.031, along])
            for side, along in (("Right", rear), ("Left", front))
        ]
        for side, offset in offsets:
            _arm(actor, tracks, m, bind, 1.76, k, side, center + offset)
        fields = distances(bank, key, k)
        apply_pose(
            actor,
            tracks,
            k,
            fit(actor, tracks, k, fields, 32, np.zeros((2, 3)), True),
            32,
        )
        m = world(actor, tracks, k)
        # Project onto both reach spheres before solving the two arms.
        # Independent IK leaves the low stock beyond the support hand.
        for _ in range(6):
            for side, offset in offsets:
                center = _grasp(actor, m, side, center + offset) - offset
        for side, offset in offsets:
            _arm(actor, tracks, m, bind, 1.76, k, side, center + offset)
        _put(tracks, k, "Crossbow", center, axes)

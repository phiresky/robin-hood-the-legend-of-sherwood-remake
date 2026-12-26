"""Follow the hand-held bow through recoveries, searches and impacts."""

import numpy as np
from motion_robin import _cloud, _register
from motion_sit import _roll
from refine_guards import setup
from refine_ranged import _grasp
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow, _put, basis
from scipy.spatial.transform import Rotation

# Measured center and orthogonal limb and face directions of the stave.
_SEARCH = (
    ((7, 25, 8), (-51, 32, 80), (12, -89, 44)),
    ((11, 19, 9), (-30, 29, 91), (27, -89, 37)),
    ((12, 14, 9), (-22, 20, 96), (27, -93, 25)),
    ((13, 14, 8), (-16, 17, 97), (41, -88, 23)),
    ((12, 14, 9), (-22, 20, 96), (27, -93, 25)),
    ((11, 19, 10), (-28, 26, 92), (28, -90, 34)),
    ((7, 25, 8), (-51, 32, 80), (12, -89, 44)),
)
_RISE = (
    ((12, 3, 7), (16, -2, 99), (56, -82, -11)),
    ((4, 17, 10), (-90, 37, -25), (-11, 36, 93)),
    ((6, 18, 13), (-92, 39, 0), (24, 57, 79)),
    ((1, 24, 23), (-89, 46, 6), (21, 28, 94)),
    ((9, 14, 25), (-52, 57, 63), (60, -28, 75)),
    ((13, 12, 12), (-3, 12, 99), (52, -85, 12)),
    ((9, 19, 8), (-31, 19, 93), (37, -88, 30)),
    ((4, 30, 17), (-81, 53, 23), (-5, -47, 88)),
    ((2, 29, 17), (-83, 53, 18), (-11, -48, 87)),
    ((1, 27, 17), (-84, 51, 17), (-24, -64, 73)),
    ((-2, 28, 19), (-89, 45, 5), (-11, -34, 93)),
)
# Stock center, yaw, elevation, cant, then free right palm if one-handed.
_STOCK = {
    "Hitting": (
        (-8, 30, 11, -80, 2, 48, None),
        (-9, 32, 13, -85, -4, 101, (-11, 34, -5)),
        (-8, 25, 13, -80, 15, 150, (-11, 33, -7)),
        (15, 26, -3, 63, -20, 129, (0, 39, 31)),
        (15, 26, -3, 63, -20, 129, (0, 39, 31)),
        (16, 26, 7, 15, -1, 98, (-6, 36, 22)),
        (8, 27, 15, -23, 33, 67, (-7, 40, 6)),
        (3, 28, 17, -22, 38, 28, (-8, 34, 7)),
    ),
    "TakingNet": (
        (-1, 26, 15, -18, 14, 65, None),
        (6, 22, 14, -4, 4, 74, (-9, 24, 17)),
        (11, 18, 8, 2, -9, 80, (-6, 13, 16)),
        (12, 15, 7, 5, -12, 88, (-6, 8, 17)),
        (12, 15, 7, 5, -12, 88, (-6, 8, 17)),
        (11, 18, 8, 2, -9, 80, (-6, 13, 16)),
        (6, 22, 14, -4, 4, 74, (-9, 24, 17)),
        (-1, 26, 15, -18, 14, 65, None),
    ),
    "FallingInHole": (
        (-1, 29, 12, 34, 25, 8, None),
        (-1, 30, 11, 39, 24, 8, None),
        (0, 27, 16, -33, 50, 26, None),
        (1, 29, 15, -25, 53, 24, None),
        (0, 28, 14, -33, 49, 29, None),
    ),
    "Rolling": (
        (1, 14, 10, 20, 43, 9, None),
        (1, 19, -3, 150, 44, 170, None),
        (1, 10, -10, 160, -41, 170, None),
        (1, 6, 2, 30, -53, 8, None),
    ),
    "GettingFreeFromWasp": (
        (-2, 30, 15, -34, 31, 38, None),
        (-2, 30, 15, -34, 31, 38, None),
        (6, 31, 21, -22, 35, 64, (-12, 46, 6)),
        (15, 25, 15, 3, 35, 84, (-18, 37, 11)),
        (12, 33, 11, 94, 26, 76, (-14, 28, 16)),
        (14, 31, 5, 119, 31, 71, (-9, 30, 17)),
    ),
}
_STOP = "TransitionRunningAlertedWaitingAlerted"


def select(bank, actions):
    if bank.startswith("Crossbowman"):
        return actions & (set(_STOCK)), repair, (_STOP,)
    if bank.startswith("Archer"):
        return (
            actions
            & {
                "StandingUpBow",
                "StandingUpSword",
                "WakingUp",
                "DrinkingAle",
                "Searching",
            },
            repair,
            ("StandingUpBow", "Searching", "TransitionRaisingSword"),
        )
    return set(), repair, ()


def repair(bank, clip, actor, tracks, original):
    name = clip.name
    bind, h, px = _dimensions(actor, bank)
    data = setup(actor)
    refs = {c.name: c for c in actor.a.animations}
    roll = _roll(actor, tracks, h, bind) if name == "Rolling" else None

    def world(i):
        return actor.transforms({a: v[i] for a, v in tracks.items()})

    for i in range(len(clip.extras["frames"])):
        j = i
        if name in _STOCK:
            base = roll if roll is not None else original
            if name == "FallingInHole":
                base = tracks_for(actor, refs[_STOP])
            if name == "Hitting" and i == 3:
                j = 4
            family = "Crossbowman00"
        else:
            family = "Archer00"
            if name.startswith("Standing"):
                ref = "StandingUpBow"
                pose = _RISE[i]
                if name == "StandingUpSword" and i >= 7:
                    ref = "TransitionRaisingSword"
                    j = i - 6
                    pose = (
                        ((7, 28, 11), (-76, 44, 48), (65, 45, 61)),
                        ((0, 37, 17), (-78, 44, 44), (53, 84, 10)),
                    )[i - 7]
            else:
                if name == "DrinkingAle" and i >= 4:
                    # After picking up the tankard he slings the bow.
                    grip, up, front = (
                        ((-2, 39, 4), (61, 66, 44), (-41, 74, -53)),
                        ((0, 43, -5), (64, 75, 15), (-31, 43, -85)),
                        ((0, 39, -10), (58, 79, -19), (-19, -9, -98)),
                        ((0, 38, -11), (57, 80, -21), (-18, -13, -97)),
                        ((1, 38, -11), (59, 79, -19), (-10, -16, -98)),
                        ((0, 38, -11), (56, 80, -21), (-16, -14, -98)),
                    )[i - 4]
                    body, _ = _cloud(family, clip.extras["actionId"], i)
                    _register(actor, tracks, i, body, data, px, False)
                    _bow(tracks, i, 1.78, np.array(grip) / 32, basis(up, front), None)
                    continue
                ref = "Searching"
                if name == "WakingUp":
                    j = (0, 1, 3, 2, 3, 2, 5, 6)[i]
                pose = _SEARCH[j]
            base = tracks_for(actor, refs[ref])
        for key in tracks.keys() & base.keys():
            tracks[key][i] = base[key][j]
        spine = actor.names["Spine02"]
        before = world(i)[spine]
        body, _ = _cloud(family, clip.extras["actionId"], i)
        _register(actor, tracks, i, body, data, px, roll is not None)
        m = world(i)
        if name in _STOCK:
            x, y, z, yaw, pitch, cant, free = _STOCK[name][i]
            axes = Rotation.from_euler(
                "YXZ", [yaw, -pitch, cant], degrees=True
            ).as_matrix()
            center = np.array([x, y, z]) / 32
            offsets = {"Left": axes @ [0, -0.031, 0.066 if free is None else 0]}
            if free is None:
                offsets["Right"] = axes @ [0, -0.031, -0.155]
            else:
                _arm(actor, tracks, m, bind, h, i, "Right", np.array(free) / 32)
            for _ in range(5):
                for side, offset in offsets.items():
                    center = _grasp(actor, m, side, center + offset) - offset
            for side, offset in offsets.items():
                _arm(actor, tracks, m, bind, h, i, side, center + offset)
            _put(tracks, i, "Crossbow", center, axes)
            tracks["Crossbow", "scale"][i] = 0.90
        else:
            shift = m[spine] @ np.linalg.inv(before)
            p = tracks["Quiver", "translation"][i]
            q = tracks["Quiver", "rotation"][i]
            p[:] = shift[:3, :3] @ p + shift[:3, 3]
            q[:] = (
                Rotation.from_matrix(shift[:3, :3]) * Rotation.from_quat(q)
            ).as_quat()
            grip, up, front = pose
            hand = _arm(actor, tracks, m, bind, h, i, "Left", np.array(grip) / 32)
            _bow(tracks, i, 1.78, hand, basis(up, front), None)

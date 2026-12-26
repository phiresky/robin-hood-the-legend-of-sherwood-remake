"""Reconstruct club swings, the charging draw and Scatlock's free-hand reach."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, arm_pose, unit
from motion_axe import READY, _seat
from refine_guards import hull, refine
from repair_merry import palm
from repair_mounted import _dimensions, _hand, _put
from revisit_nobles import _CHARGE, _body

# Right glove, club tip and shoulder turn in the four cardinal views. The
# cross-body swing shares its first six poses across three attacks.
_READY = (-6, 34, 16, -6, 55, 17, 0.68)
_SWING = [
    _READY,
    (8, 41, 17, 9, 62, 12, 1.31),
    (21, 39, 9, 17, 59, -3, 1.66),
    (22, 48, -10, 11, 57, -31, 1.95),
    (18, 39, 21, 36, 55, 8, 1.53),
    (8, 26, 36, -11, 46, 49, 1.07),
]
_ROUND = _SWING + [
    (-10, 37, 24, -22, 58, 47, 0.28),
    (-27, 49, 7, -24, 52, 30, -0.31),
    (-21, 29, 17, -2, 44, 31, 0.1),
]
_CLUB = {
    "StrikingRoundLeftSword": _ROUND,
    "StrikingSemiroundLeftSword": _ROUND,
    "StrikingLeftSword": _SWING + [(-2, 38, 30, 9, 58, 36, 0.85)],
    "StrikingLowLeftSmalltalk": [
        _READY,
        (8, 33, 23, 11, 52, 27, 1.23),
        (2, 23, 26, 11, 40, 41, 0.99),
        (-4, 12, 25, 3, 14, 46, 0.66),
        (-4, 12, 25, 3, 14, 46, 0.66),
        (-4, 24, 21, 7, 40, 35, 0.75),
    ],
    "ParryingLowSword": [
        (-12, 50, 12, 10, 40, 3, 0.6),
        (-12, 50, 12, 10, 40, 3, 0.6),
        (-9, 51, 21, 11, 53, 10, 0.5),
        (-15, 46, 25, 5, 53, 25, 0.54),
        (-15, 46, 25, 5, 53, 25, 0.54),
        (-13, 38, 19, 3, 48, 21, 0.58),
        _READY,
    ],
    "HittingTarget": [
        _READY,
        (-10, 36, 14, -33, 45, 2, 0.4),
        (-24, 43, 9, -40, 43, -10, -0.3),
        (-31, 44, 2, -31, 38, -27, -0.67),
        (-5, 31, 27, -25, 40, 32, 0.7),
        (8, 27, 31, -3, 16, 46, 1.04),
        (8, 27, 31, -3, 16, 46, 1.04),
        (-9, 34, 23, 3, 40, 41, 0.55),
    ],
}
_CHARGING = "TransitionCharging"
_SEARCH = {"WakingUp", "Searching"}
# Axe center and axis from the run, overhead windup and follow-through.
_RUSH = [
    (-14, 44, 16, -0.6, 0.79, -0.08),
    (-4, 60, -10, -0.16, 0.33, -0.94),
    (0, 49, -27, 0, -0.16, -0.99),
    (0, 37, 43, 0, 0.49, 0.87),
    (0, 27, 33, -0.07, 0.42, 0.9),
    (0, 27, 33, -0.07, 0.42, 0.9),
    (-24, 34, 34, -0.67, 0.37, 0.65),
    (-19, 34, 28, -0.67, 0.4, 0.65),
    READY[:6],
    READY[:6],
]
# Glove and tip for the trainer's short blade. The buckler moves with
# the off-hand as he pivots through the charge.
_TRAINER = [
    (-15, 34, 10, -16, 48, 18),
    (-15, 33, 9, -16, 47, 19),
    (-14, 28, 8, -14, 40, 19),
    (-13, 24, 10, -21, 31, 24),
    (-21, 32, 1, -14, 47, 6),
    (-21, 32, 1, -14, 47, 6),
    (-20, 37, 4, -10, 51, 1),
    (-20, 31, 12, -24, 47, 12),
    (-6, 29, 29, 2, 34, 41),
    (5, 30, 20, 4, 43, 27),
]


def select(bank, actions):
    keys = {
        "MerryManC": set(_CLUB),
        "Scatlock": _SEARCH | {_CHARGING},
        "Trainer": {_CHARGING},
    }
    return keys.get(bank, set()) & actions, repair, ()


def _axe(name, k, count):
    if name in _SEARCH:
        mid = 0 < k < count - 1
        pose = (25 if mid else 28, 1.52 if mid else 1.0, -0.62, (5, 2), (5, -1))
        if mid:
            return pose, (-18, 26, 2), (1, 9 if k % 2 else 4, 29), (0.30, -0.19, 0.94)
        return pose, (-15, 33, 3), (-3, 19, 24), (0.08, 0.84, 0.54)
    tip = np.array(_RUSH[k][:3])
    axis = unit(np.array(_RUSH[k][3:]))
    y, pitch, yaw, right, left = _CHARGE[k]
    pose = (y, (-0.2 if k in (1, 2) else pitch), yaw, right, left)
    return pose, tip - 13 * axis, tip - 27 * axis, axis


def _club(name, k):
    row = _CLUB[name][k]
    pitch = 0.43
    y = 28
    right, left = (5, 1), (5, 0)
    if name == "ParryingLowSword":
        y = [27, 27, 29, 35, 35, 31, 28][k]
        right, left = [
            ((5, 0), (5, 0)),
            ((5, 0), (5, 0)),
            ((5, 0), (13, 8)),
            ((20, 4), (22, 7)),
            ((20, 4), (22, 7)),
            ((11, 1), (11, 6)),
            ((5, 1), (5, 0)),
        ][k]
    elif name == "HittingTarget":
        pitch = [0.43, 0.5, 0.5, 0.4, 0.89, 1.02, 1.02, 0.68][k]
    elif name == "StrikingLowLeftSmalltalk":
        pitch = [0.43, 0.42, 0.65, 0.76, 0.76, 0.66][k]
        if k in (3, 4):
            y = 23
    else:
        pitch = [0.43, 0.38, 0.32, 0.11, 0.67, 1.1, 0.95, 0.69, 0.66][k]
    return (y, pitch, row[6], right, left), row[:3], (12, y - 1, 4), row[3:6]


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    name = clip.name
    for k in range(n):
        if bank == "Scatlock":
            pose, right, left, direction = _axe(name, k, n)
            tracks["Shield", "scale"][k] = 0
        elif bank == "Trainer":
            pose = _CHARGE[k]
            right = _TRAINER[k][:3]
            left = (10, 30, 13 if k < 4 else 19)
            tip = _TRAINER[k][3:]
        else:
            pose, right, left, tip = _club(name, k)
        m = _body(actor, tracks, k, bind, px, pose)
        for side, goal in (("Right", right), ("Left", left)):
            _hand(actor, bind, m, h, tracks, k, side, np.array(goal) / px)
        target = hull(bank, name, k)
        if target:
            refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
        m = actor.transforms({key: v[k] for key, v in tracks.items()})
        grip = palm(actor, m, "Right", h)
        if bank == "Scatlock":
            # A downward elbow pole flips behind the shoulder when the axe
            # passes overhead. Lead with the elbows until the downswing.
            for side, sign in (("Left", 1), ("Right", -1)):
                pole = np.array(
                    [sign, -0.26, 0.53 if k < 4 and name == _CHARGING else -0.3]
                )
                for (idx, kind), rot in arm_pose(
                    actor, m, bind, h, side, palm(actor, m, side, h), pole
                ).items():
                    tracks[actor.nodes[idx].name, kind][k] = Rotation.from_matrix(
                        rot
                    ).as_quat()
            m = actor.transforms({key: v[k] for key, v in tracks.items()})
            grip = palm(actor, m, "Right", h)
            axis = unit(np.array(direction))
            edge = np.array([0.0, 1.0, 0.0]) if k < 8 else np.array(READY[6:])
            edge = unit(edge - (axis @ edge) * axis)
            _put(
                tracks,
                k,
                "Axe",
                grip - (15 if name in _SEARCH else 8) * axis / px,
                np.stack([edge, axis, np.cross(edge, axis)], 1),
            )
            _seat(actor, tracks, k, px, (13, None if name in _SEARCH else 27))
        else:
            d = unit(np.array(tip) - 0.5 * (np.array(right) + grip * px))
            tool = "Club" if bank == "MerryManC" else "Sword"
            _put(tracks, k, tool, grip, align([0, 1, 0], d))
            if bank == "Trainer":
                hand = palm(actor, m, "Left", h)
                _put(tracks, k, "Shield", hand, align([0, 0, 1], [0.85, 0, 0.4]))
    if bank == "Scatlock":
        _transport(actor, tracks, n)


def _transport(actor, tracks, count):
    # Transport the elbow twist around the bone's long axis. Keep the child
    # position fixed and compensate at the forearm to preserve the grip.
    for side in ("Left", "Right"):
        for name, child in (("Arm", "ForeArm"), ("ForeArm", "Hand")):
            bone = side + name
            key = bone, "rotation"
            axis = unit(np.array(actor.nodes[actor.names[side + child]].translation))
            old = Rotation.from_quat(tracks[key][:count])
            poses = old.as_matrix()
            corrected = [poses[0]]
            for pose in poses[1:]:
                previous = corrected[-1]
                corrected.append(align(previous @ axis, pose @ axis) @ previous)
            error = Rotation.from_matrix(corrected[-1].T @ poses[-1]).as_rotvec()
            fixed = Rotation.from_matrix(corrected) * Rotation.from_rotvec(
                np.linspace(0, 1, count)[:, None] * error
            )
            tracks[key][:count] = fixed.as_quat()
            if child == "ForeArm":
                sub = tracks[side + child, "rotation"][:count]
                sub[:] = (fixed.inv() * old * Rotation.from_quat(sub)).as_quat()

"""Reconstruct the axe flourish, low block and pitching gestures from opposed views."""

import numpy as np
from armfit import unit
from motion_axe import READY, REST, _seat
from motion_john import _twist
from refine_guards import hull, refine
from repair_merry import palm
from repair_mounted import _dimensions, _hand, _put
from revisit_nobles import _body
from scipy.spatial.transform import Rotation

_PARRY = "ParryingLowRightSmalltalk"
_FLOURISH = "Placeholder155"
_THREAT = {
    "Menacing",
    "TransitionWaitingSwordMenacing",
    "TransitionMenacingWaitingSword",
}
# Blade midpoint in sprite pixels, followed by the shaft and blade axes.
_BLOCK = [
    READY,
    (-11, 27, 21, 0.12, 0.57, 0.81, 1, 0, 0),
    (10, 15, 21, 0.9, -0.09, 0.45, 0, 0.8, 0.5),
    (15, 8, 14, 0.92, -0.37, 0.01, 0, 0, 1),
    (15, 8, 14, 0.92, -0.37, 0.01, 0, 0, 1),
    (-7, 23, 24, 0.40, 0.45, 0.8, 0.95, -0.3, -0.2),
]
_THRUST = [
    READY,
    (15, 39, 35, 0.22, 0.47, 0.85, 0.9, 0.2, -0.4),
    (0, 15, 46, -0.21, -0.29, 0.93, 1, 0, 0),
]
_SPIN = [
    REST,
    (-16, 42, 8, -0.52, 0.84, 0.13, 0.8, 0.42, -0.22),
    (-15, 41, -3, 0.12, 0.87, -0.47, 0.98, -0.21, 0),
    (-16, 43, -8, 0.55, 0.72, -0.41, 0.7, -0.53, 0.1),
    (-16, 50, -3, 0.81, 0.56, -0.1, 0.5, -0.51, 0.64),
    (-11, 48, -12, 0.89, 0.34, -0.32, 0.37, -0.3, 0.82),
    (-9, 48, -14, 0.92, 0.16, -0.37, 0.28, -0.38, 0.86),
    (-6, 49, -11, 0.92, 0.14, -0.38, 0.22, -0.25, 0.84),
    (-4, 50, -5, 0.87, 0.31, -0.42, 0.41, -0.24, 0.82),
    (-1, 40, 9, 0.89, 0.45, -0.16, 0.41, -0.58, 0.7),
    READY,
    READY,
]


def select(bank, actions):
    targets = {
        "LittleJohn": {"HandlingTarget"},
        "MerryManC": {"UsingLever"},
        "MerryManB": {"ThrowingApple", "Taking", "Healing"},
        "Scatlock": {_PARRY, _FLOURISH, "DrinkingAle", "TakingNet"} | _THREAT,
    }
    return targets.get(bank, set()) & actions, repair, ()


def _axe(action, k):
    if action == _PARRY:
        return _BLOCK[k], (24, 10) if 2 <= k <= 4 else (12, 27)
    if action == _FLOURISH:
        return _SPIN[k], (7, None) if 1 <= k <= 9 else (12, 27)
    i = 2 if action == "Menacing" else 2 - k if action.endswith("Sword") else k
    return _THRUST[i], (24, 14) if i else (12, 27)


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    action = clip.name
    last = None
    for k in range(n):
        target = hull(bank, action, k)
        if bank in ("MerryManC", "LittleJohn"):
            _gesture(actor, tracks, k, bind, h, px, target, bank)
            continue
        if bank == "MerryManB":
            if action == "ThrowingApple":
                _throw(actor, tracks, k, bind, h, px, target)
            else:
                _fork_use(actor, tracks, k, bind, h, px, target, action)
            continue
        free = (13, 28, 5)
        if action in ("DrinkingAle", "TakingNet"):
            i = k + 2 if action == "DrinkingAle" else (0, 1, 2, 3, 3, 3, 1, 0, 0, 0)[k]
            row, holds, free, pitch, yaw = _REACH[i]
            _body(actor, tracks, k, bind, px, (28, pitch, yaw, (4, 2), (4, 1)))
        else:
            row, holds = _axe(action, k)
        tip, axis, edge = np.array(row, dtype=float).reshape(3, 3)
        axis = unit(axis)
        edge = unit(edge - (edge @ axis) * axis)
        if last is not None and edge @ last < 0:
            edge = -edge
        last = edge
        _put(
            tracks,
            k,
            "Axe",
            (tip - 21 * axis) / px,
            np.stack([edge, axis, np.cross(edge, axis)], 1),
        )
        m = actor.transforms({key: v[k] for key, v in tracks.items()})
        for side, offset in zip(("Right", "Left"), holds):
            goal = tip - offset * axis if offset else np.array(free)
            _hand(actor, bind, m, h, tracks, k, side, goal / px)
        if target:
            temp = dict(tracks)
            for path in ("translation", "rotation"):
                temp["Pole", path] = tracks["Axe", path]
            refine(
                actor, temp, k, px, target, False, False, preserve_hands=None in holds
            )
        _seat(actor, tracks, k, px, holds)
    if n > 2:
        for side in ("Right", "Left"):
            _twist(actor, tracks, n, side, h, px)


# Fork midpoint, direction towards the tines, throwing hand, torso yaw,
# lateral lean and the travelling foot. Frames 7-10 hold the wind-up.
_WIND = (-9, 28, 10, -1, 0, 0, -18, 32, -21, -1.45, 0.64, 25, 22)
_FORK = [
    (-7, 27, 13, -0.94, 0.34, 0.1, -11, 28, 13, 0, 0, 4, 0),
    (0, 26, 10, -0.58, 0.44, 0.74, -5, 28, 17, -0.2, 0, 4, 0),
    (14, 29, 5, 0.23, 0.14, 0.95, 9, 23, 11, -0.6, 0, 4, 0),
    (15, 30, 4, 0.5, 0.21, 0.84, 7, 23, 9, -0.85, 0.05, 4, 0),
    (10, 28, 11, -0.36, 0.19, 0.91, -23, 27, -10, -1.2, 0.43, 14, 12),
    (-6, 26, 13, -0.94, 0.05, -0.28, -19, 30, -13, -1.5, 0.65, 19, 19),
    (-5, 28, 12, -0.98, 0, -0.1, -19, 29, -17, -1.55, 0.65, 23, 20),
    _WIND,
    _WIND,
    _WIND,
    _WIND,
    (11, 40, 1, 0.29, 0.12, 0.95, -20, 24, 7, -0.85, 0.7, 9, 8),
    (5, 34, -10, 0.99, -0.06, 0.04, 10, 26, 14, 0.62, -0.38, 4, 3),
]
_FORK.extend([_FORK[2], _FORK[1]])


def _throw(actor, t, k, bind, h, px, target):
    row = _FORK[k]
    center = np.array(row[:3], float)
    axis = unit(np.array(row[3:6], float))
    yaw, roll, up, z = row[9:]
    _body(actor, t, k, bind, px, (26, 0.26, yaw, (4, 0), (up, z)))
    spine = t["Spine02", "rotation"]
    spine[k] = (Rotation.from_euler("z", roll) * Rotation.from_quat(spine[k])).as_quat()
    m = actor.transforms({key: v[k] for key, v in t.items()})
    _hand(actor, bind, m, h, t, k, "Right", np.array(row[6:9]) / px)
    _hand(actor, bind, m, h, t, k, "Left", (center - 5 * axis) / px)
    if target:
        refine(actor, t, k, px, target, False, False, preserve_hands=True)
    m = actor.transforms({key: v[k] for key, v in t.items()})
    grip = palm(actor, m, "Left", h)
    edge = np.array([0.0, 1.0, 0.0])
    edge = unit(edge - (edge @ axis) * axis)
    _put(
        t,
        k,
        "Pole",
        grip + 5 * axis / px,
        np.stack([edge, axis, np.cross(edge, axis)], 1),
    )


_HEAL = [
    (-7, 27, 13, -0.94, 0.34, 0.1, None),
    (2, 25, 14, -0.69, 0.53, 0.45, None),
    (11, 26, 12, -0.40, 0.74, 0.50, (4, 26, 11)),
    (16, 26, 10, -0.27, 0.85, 0.41, (7, 26, 12)),
    (16, 28, 5, -0.17, 0.97, 0.18, (10, 32, 14)),
    (14, 28, 3, -0.08, 0.99, 0.09, (-1, 28, 21)),
    (13, 26, 10, -0.14, 0.91, 0.39, (2, 20, 19)),
    (2, 25, 14, -0.69, 0.53, 0.45, (-7, 28, 16)),
    (-7, 27, 13, -0.94, 0.34, 0.1, None),
]
_PICK = [
    (-7, 27, 13, -0.94, 0.34, 0.1, None),
    (-7, 22, 12, -0.97, 0.25, 0.12, None),
    (-7, 17, 14, -0.98, 0.14, 0.12, None),
    (-7, 13, 16, -0.99, 0.03, 0.12, None),
    (-7, 13, 16, -0.99, 0.03, 0.12, None),
    (-2, 1, 17, -0.99, 0, -0.12, None),
]
_PICK.extend([_PICK[5], _PICK[5], *_PICK[1:5][::-1]])


def _fork_use(actor, t, k, bind, h, px, target, action):
    taking = action == "Taking"
    row = (_PICK if taking else _HEAL)[k]
    center = np.array(row[:3], float)
    axis = unit(np.array(row[3:6], float))
    if taking:
        i = min(k, 12 - k, 5)
        _body(
            actor,
            t,
            k,
            bind,
            px,
            (
                [26, 23, 20, 15, 15, 14][i],
                [0.25, 0.36, 0.48, 0.56, 0.56, 1.03][i],
                0,
                (4, -i * 2),
                (4, i * 2),
            ),
        )
    m = actor.transforms({key: v[k] for key, v in t.items()})
    hands = {"Right": center + 5 * axis, "Left": center - 11 * axis}
    if row[6] is not None:
        hands["Right"] = np.array(row[6])
        hands["Left"] = center - 3 * axis
    if taking and 5 <= k <= 7:
        hands["Left"] = np.array([6, 12, 16])
    for side, goal in hands.items():
        _hand(actor, bind, m, h, t, k, side, goal / px)
    if target:
        refine(actor, t, k, px, target, False, False, preserve_hands=True)
    m = actor.transforms({key: v[k] for key, v in t.items()})
    if row[6] is not None:
        center = palm(actor, m, "Left", h) * px + 3 * axis
    elif not (taking and 5 <= k <= 7):
        right, left = [palm(actor, m, s, h) * px for s in ("Right", "Left")]
        axis = unit(right - left)
        center = right - 5 * axis
    edge = np.array([0.0, 0.0, 1.0])
    edge = unit(edge - (edge @ axis) * axis)
    _put(t, k, "Pole", center / px, np.stack([edge, axis, np.cross(edge, axis)], 1))


# The staff stays on John's back while both hands turn the target.
_HANDLE = [
    ((-18, 39, 16), (-5, 40, 16)),
    ((-14, 35, 22), (-11, 40, 21)),
    ((-14, 36, 17), (-12, 39, 16)),
    ((-15, 33, 8), (-12, 38, 7)),
    ((-14, 34, 2), (-12, 36, 1)),
    ((-13, 37, 8), (-6, 39, 9)),
    ((-18, 39, 16), (-5, 40, 16)),
]
_KICK = [(4, 0), (6, -6), (10, -10), (7, 3), (13, 20), (13, 20), (7, 12), (4, 0)]


def _gesture(actor, t, k, bind, h, px, target, bank):
    lever = bank == "MerryManC"
    if lever:
        _body(
            actor,
            t,
            k,
            bind,
            px,
            (29, -0.16 if k in (4, 5) else 0.03, 0.15, _KICK[k], (4, 0)),
        )
        right = (-2, 42 if k in (4, 5) else 40, 11)
        left = (15 if k in (1, 2, 3) else 9, 25, 0)
    else:
        right, left = _HANDLE[k]
    m = actor.transforms({key: v[k] for key, v in t.items()})
    for side, goal in (("Right", right), ("Left", left)):
        _hand(actor, bind, m, h, t, k, side, np.array(goal) / px)
    if target:
        refine(actor, t, k, px, target, False, False, preserve_hands=True)
    if lever:
        m = actor.transforms({key: v[k] for key, v in t.items()})
        grip = palm(actor, m, "Right", h)
        axis = unit(np.array([-0.22, 0.67, -0.71]))
        edge = unit(np.cross(axis, [0.0, 0.0, 1.0]))
        _put(t, k, "Club", grip, np.stack([edge, axis, np.cross(edge, axis)], 1))


# The pickup and drink share the low reach. The haft swings behind the
# right shoulder during the bend and passes to the left on the rise.
_LOW = (
    (-8, 22, 6, 0.5, -0.35, 0.8, 0.82, 0, -0.52),
    (19, None),
    (-3, 4, 23),
    1.45,
    -1.01,
)
_CARRY = (12, 39, 13, 0, 0.62, 0.79, 0.64, 0.62, -0.52)
_REACH = [
    (REST, (12, 27), None, 0.22, -0.16),
    (
        (-15, 41, 12, 0.1, 0.79, 0.60, 0.22, 0.58, -0.8),
        (15, None),
        (2, 25, 19),
        0.66,
        -0.43,
    ),
    (
        (-17, 41, 9, 0.05, 0.80, 0.6, 0.35, 0.55, -0.77),
        (17, None),
        (-5, 17, 26),
        0.98,
        -0.76,
    ),
    _LOW,
    _LOW,
    (
        (12, 38, 16, -0.1, 0.4, 0.91, 0.56, 0.78, -0.31),
        (None, 18),
        (-1, 23, 20),
        0.70,
        0.47,
    ),
    (_CARRY, (None, 17), (-2, 29, 17), 0.37, 0.25),
    (_CARRY, (None, 17), (-1, 36, 14), 0.12, 0.08),
    (_CARRY, (None, 17), (-1, 42, 12), 0.03, 0.04),
    (_CARRY, (None, 17), (-1, 49, 10), -0.17, 0.04),
    (_CARRY, (None, 17), (-1, 39, 12), -0.02, 0.04),
]

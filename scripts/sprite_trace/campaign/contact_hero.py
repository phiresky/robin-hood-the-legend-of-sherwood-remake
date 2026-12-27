"""Fit handoffs, weapon grips and low strikes against sixteen sprite views."""

import numpy as np
from armfit import unit
from motion_axe import READY, REST, _seat
from motion_john import _twist
from refine_guards import hull, refine
from repair_merry import palm
from repair_mounted import _dimensions, _hand, _put
from repair_robin import _pose
from scipy.spatial.transform import Rotation

_RAISE = "TransitionRaisingSword"
_LOWER = "TransitionLoweringSword"
_DRAW = {_RAISE, _LOWER}
_WASP = "GettingFreeFromWasp"
_TAUNT = "Provoking"
_NET = "WriggleUnderNet"
_LOW = "StrikingLowRightSmalltalk"
_PARRY = "ParryingLeftSmalltalk"
_HIT = "HittingTarget"


def select(bank, actions):
    extra = {
        "Scatlock": {_WASP, _TAUNT},
        "RobinHood": {"BeingWeakSword"},
        "RobinTown": {
            _LOW,
            "ParryingLowRightSmalltalk",
            "ExecutingSword",
            _HIT,
            "ParryingRightSmalltalk",
            "StrikingLeftSmalltalk",
            "StrikingLowLeftSmalltalk",
            "StrikingRoundRightSword",
            "StrikingSemiroundRightSword",
        },
        "LadyMarian": {_PARRY, "StrikingLowLeftSmalltalk", _LOW},
        "Stuteley": {_HIT, "StrikingRoundLeftSword", "StrikingSemiroundLeftSword"},
        "WillScarlet": {_NET},
    }
    return actions & (extra[bank] | _DRAW) if bank in extra else set(), repair, ()


def _world(actor, t, k):
    return actor.transforms({key: v[k] for key, v in t.items()})


# Forward pitch and the opposed profile distinguish the blade from the
# wooden butt while Scatlock plants the axe to gesture.
_AXE = [
    READY,
    (-17, 43, 9, -0.74, 0.65, -0.04, 0.55, 0.68, 0.4),
    REST,
    (-16, 21, 12, -0.9, -0.42, -0.08, -0.32, 0.56, 0.77),
    (-9, 8, 14, -0.6, -0.8, 0.01, 0, 0, 1),
    (0, 5, 14, 0, -1, -0.15, 0, 0, 1),
]
_SWAT = [
    (-9, 33, 14, -0.82, 0.5, 0.18, 0.5, 0.86, 0),
    (-9, 34, 21, -0.85, 0.46, 0.24, 0.5, 0.85, 0.1),
    (-10, 37, 21, -0.89, 0.38, 0.21, 0.4, 0.9, 0.16),
    (-10, 38, 21, -0.85, 0.5, 0.2, 0.48, 0.86, 0.04),
    (-13, 36, 13, -0.81, 0.55, 0.14, 0.56, 0.83, 0),
]


def _axe(actor, t, k, h, px, bind, target, name):
    i = min(k, 11 - k)
    swat = name == _WASP
    tip, axis, edge = np.array(_SWAT[k] if swat else _AXE[i], float).reshape(3, 3)
    axis = unit(axis)
    edge = unit(edge - (edge @ axis) * axis)
    holds = (None, 21) if swat else (None, 32) if i == 5 else (12, 27)
    m = _world(actor, t, k)
    for side, offset in zip(("Right", "Left"), holds):
        if offset is not None:
            goal = tip - offset * axis
        elif swat:
            goal = np.array(
                [(-10, 30, 9), (-14, 38, 0), (-11, 46, 5), (-15, 43, 1), (-19, 32, 1)][
                    k
                ]
            )
        else:
            goal = np.array([1, 45, 19] if k in (5, 8) else [2, 48, 16])
        _hand(actor, bind, m, h, t, k, side, goal / px)
    _put(
        t,
        k,
        "Axe",
        (tip - 21 * axis) / px,
        np.stack([edge, axis, np.cross(edge, axis)], 1),
    )
    if target:
        refine(actor, t, k, px, target, False, False, preserve_hands=True)
    _seat(actor, t, k, px, holds)


def repair(bank, clip, actor, t, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    name = clip.name
    for k in range(n):
        target = hull(bank, name, k)
        if name in (_WASP, _TAUNT):
            _axe(actor, t, k, h, px, bind, target, name)
            continue
        if target:
            refine(actor, t, k, px, target, False, False, preserve_hands=True)
        world = _world(actor, t, k)
        if bank == "Scatlock":
            _seat(actor, t, k, px, (12, 27))
        elif bank == "WillScarlet":
            _will(actor, t, k, h, px, world, name)
        elif bank == "RobinHood":
            _staff(actor, t, k, h, px, world, name, bind)
        else:
            _blade(actor, t, k, h, px, world, name, bank, bind, n)
    if bank in ("LadyMarian", "RobinTown"):
        # Both sword meshes have half-turn symmetry about local Y. Select
        # the closer roll without changing the blade direction or position.
        q = t["Sword", "rotation"]
        half = Rotation.from_quat([0, 1, 0, 0])
        for k in range(1, n):
            alternate = (Rotation.from_quat(q[k]) * half).as_quat()
            if abs(q[k - 1] @ alternate) > abs(q[k - 1] @ q[k]):
                q[k] = alternate
    for side in ("Right", "Left"):
        _twist(actor, t, n, side, h, px)


def _will(actor, t, k, h, px, m, name):
    base = t["Flail", "translation"][k]
    grip = min(
        (palm(actor, m, side, h) for side in ("Left", "Right")),
        key=lambda p: np.linalg.norm(base - p),
    )
    if name == _NET:
        # The ball trails down and outwards alongside the prone body.
        axis = unit(np.array([0.78, -0.31, 0.55]))
        eye = grip + 0.226 * h * axis
        _pose(t, "Flail", k, grip, axis)
        _pose(t, "Chain", k, eye, unit(np.array([-0.56, -0.8, 0.26])))
    else:
        t["Chain", "translation"][k] += grip - base
        base[:] = grip


def _staff(actor, t, k, h, px, m, name, bind):
    base = t["Staff", "translation"][k]
    axis = Rotation.from_quat(t["Staff", "rotation"][k]).as_matrix()[:, 1]
    if name == _RAISE and k in (4, 5):
        # The off hand is still clear on the upswing. It joins the staff
        # only when Robin settles into the diagonal combat guard.
        center, direction, free = (
            ((-7, 29, 11), (0.16, 0.76, 0.63), (10, 32, 8))
            if k == 4
            else ((-6, 34, 16), (-0.17, 0.97, 0.16), (10, 31, 9))
        )
        axis = unit(np.array(direction))
        _pose(t, "Staff", k, np.array(center) / px, axis)
        _hand(actor, bind, m, h, t, k, "Left", np.array(free) / px)
        _hand(actor, bind, m, h, t, k, "Right", base)
        m = _world(actor, t, k)
        base[:] = palm(actor, m, "Right", h)
        return
    if name == _RAISE and not k or name == _LOWER and k == 4:
        return
    both = (
        name not in _DRAW or (name == _RAISE and k == 6) or (name == _LOWER and k == 0)
    )
    for side in ("Right", "Left") if both else ("Right",):
        hand = palm(actor, m, side, h)
        goal = base + ((hand - base) @ axis) * axis
        if np.linalg.norm(goal - hand) * px < 5:
            _hand(actor, bind, m, h, t, k, side, goal)


# These keys are easiest to read in the two side views. The short blade
# can disappear into a sleeve head-on, especially at the bottom of a cut.
_AXES = {
    ("RobinTown", _LOW): [
        (0, 12, 17),
        (-4, 19, 3),
        (-8, 14, 9),
        (-4, 3, 20),
        (-4, 3, 20),
        (0, 7, 18),
    ],
    ("LadyMarian", _PARRY): [
        (0, 16, 12),
        (5, 14, 11),
        (16, 3, 5),
        (12, -11, 6),
        (12, -11, 6),
        (14, 7, 8),
    ],
    ("Stuteley", _HIT): [
        (0, 9, 3),
        (-1, 10, 1),
        (2, 9, -3),
        (-4, 6, -6),
        (-6, 6, 5),
        (-1, 0, 10),
        (-1, 0, 10),
        (5, 4, 8),
    ],
}


def _blade(actor, t, k, h, px, m, name, bank, bind, n):
    tool = "Hatchet" if bank == "Stuteley" else "Sword"
    if not t[tool, "scale"][k].any():
        return
    grip = t[tool, "translation"][k]
    if bank == "RobinTown" and name in _DRAW:
        stage = k if name == _RAISE else n - 1 - k
        if stage == 0:
            return
        if stage < 5:
            _hand(actor, bind, m, h, t, k, "Right", grip)
            return
    goal = grip.copy()
    if bank == "RobinTown" and name == _LOW:
        goal = (
            np.array(
                [
                    (-3, 34, 22),
                    (-11, 34, 15),
                    (-5, 31, 20),
                    (0, 23, 29),
                    (0, 23, 29),
                    (-2, 29, 25),
                ][k]
            )
            / px
        )
    if np.linalg.norm(palm(actor, m, "Right", h) - goal) * px > 1.3:
        _hand(actor, bind, m, h, t, k, "Right", goal)
        m = _world(actor, t, k)
    grip[:] = palm(actor, m, "Right", h)
    if (bank, name) in _AXES:
        _pose(t, tool, k, grip, unit(np.array(_AXES[bank, name][k], float)))

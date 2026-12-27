"""Reconcile sword tips with their grips during falls, draws and gestures."""

import numpy as np
from armfit import align, unit
from refine_guards import hull, refine
from refine_soldiers import world
from repair_cast import tracks_for
from repair_mounted import _dimensions, _hand
from repair_soldiers import trace
from scipy.spatial.transform import Rotation

_DRAW = "TransitionRaisingSword"
_PUT = "TransitionLoweringSword"
_CHARGE = "TransitionCharging"
_FALL = "FallingBackSword"
_LEFT = "ParryingLowLeftSmalltalk"
_RIGHT = "ParryingLowRightSmalltalk"
_GRAB = "GettingFreeFromWasp"
_TO_SEAT = "TransitionWaitingUprightSitting"
_FROM_SEAT = "TransitionSittingWaitingUpright"
_WINDUP = {"StrikingLeftSmalltalk", "StrikingDownSword"}
_ALERT = {"GatheringSoldiers", "DrinkingAle"}
_RUN = {
    "Transition" + source + "Running" + suffix
    for suffix in ("Alerted", "Upright")
    for source in ("Waiting" + suffix, "Walking" + suffix)
}
# In the roll the hilt stays to the right of the guard's chest. The point
# crosses the screen to the left of the body in the back view.
_ROLL = (
    ((-8, 8, 11), (35, 1, -1)),
    ((-3, 22, -5), (34, 0, -9)),
    ((-8, 10, -10), (35, -1, 0)),
    ((-7, 10, 7), (34, 2, 6)),
)
# The blade passes behind the shield in the final frames of the fall.
_FALL_A = (
    ((-18, 34, 11), (2, 21, 13)),
    ((-15, 40, 8), (11, 22, 1)),
    ((-11, 41, 7), (17, 15, -10)),
    ((-8, 37, 4), (15, 14, -14)),
    ((-8, 26, -6), (14, 12, -17)),
    ((-6, 17, -8), (14, 10, -18)),
    ((-5, 10, -6), (12, 9, -20)),
)
_FALL_B = (
    ((-10, 28, 5), (21, 4, 18)),
    ((-10, 38, 13), (14, 23, -7)),
    ((-6, 50, 5), (-4, 3, -28)),
    ((-5, 44, 2), (5, 3, -27)),
    ((-5, 29, -1), (16, 6, -22)),
    ((1, 17, -10), (14, -5, -24)),
    ((3, 11, -12), (8, 0, -27)),
)


def select(bank, actions):
    if bank.startswith("Soldier B"):
        targets = (
            _ALERT
            | _RUN
            | {"Rolling", _TO_SEAT, _FROM_SEAT, "Sitting", _GRAB, _DRAW, _PUT}
        )
    elif bank.startswith("Soldier A"):
        targets = _WINDUP | {_FALL, _LEFT, _RIGHT, _DRAW, _PUT, _CHARGE}
    elif bank.startswith("Officier B"):
        return actions & {_DRAW, _PUT, _FALL, _CHARGE}, repair, (_DRAW,)
    else:
        return set(), repair, ()
    return actions & targets, repair, ()


def two_handed(name, i):
    if name == "Rolling":
        return _ROLL[i]
    if name == _FROM_SEAT:
        name, i = _TO_SEAT, 4 - i
    if name in _RUN:
        name = "TransitionWaitingUprightRunningUpright"
    row = trace("Soldier B", name)[i]
    return row[:3], row[3:]


def repair(bank, clip, actor, tracks, original):
    name = clip.name
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    great = bank.startswith("Soldier B")
    shield = bank.startswith("Soldier A")
    ref = bank[:-2] + "00"
    if not shield and not great and name == _CHARGE:
        draw = tracks_for(actor, next(c for c in actor.a.animations if c.name == _DRAW))
        # The charge finishes with the same reach, draw and guard as the
        # standing transition. Retain the running footwork in the lead-in.
        # Bring the running arm to the belt before lifting the hilt.
        for i, point in enumerate(((-8, 32, 2), (-2, 33, 8), (5, 34, 8)), 1):
            pose = world(actor, tracks, i)
            _hand(actor, bind, pose, h, tracks, i, "Right", np.array(point) / px)
        for key in tracks.keys() & draw.keys():
            tracks[key][4:10] = draw[key][2:8]
        return
    for i in range(n):
        pose = world(actor, tracks, i)

        def palm(side, point, k=i, m=pose):
            return (
                _hand(actor, bind, m, h, tracks, k, side, np.asarray(point) / px) * px
            )

        if great:
            pos, direction = two_handed(name, i)
            grip = np.array(pos, dtype=float)
            axis = unit(np.array(direction, dtype=float))
            if name == _GRAB:
                # The free hand swats at the wasps while the left retains the sword.
                grip = palm("Left", grip)
                palm(
                    "Right",
                    (
                        (1, 32, 8),
                        (-1, 37, 8),
                        (-1, 49, -5),
                        (-9, 49, 6),
                        (-6, 45, 11),
                        (-10, 36, 14),
                    )[i],
                )
            else:
                for side, sign in (("Left", 1), ("Right", -1)):
                    offset = sign * 2.15 * axis
                    grip = palm(side, grip + offset) - offset
                palm("Left", grip + 2.15 * axis)
        elif name in {_DRAW, _PUT}:
            k = i if name == _DRAW else 7 - i
            if k < 2 or k >= 6:
                continue
            belt = tracks["Scabbard", "translation"][i] * px
            sheath = Rotation.from_quat(tracks["Scabbard", "rotation"][i]).apply(
                [0, 1, 0]
            )
            slide = (3, 9, 16, 25) if shield else (3, 5, 11, 30)
            grip = palm("Right", belt + slide[k - 2] * sheath)
            axis = unit(belt - grip) if k >= 3 else -sheath
        else:
            if name == _FALL:
                pos, direction = (_FALL_A if shield else _FALL_B)[i]
                tracks["Sword", "scale"][i] = (
                    [1, 0.94, 1] if shield else [1.2, 1.1, 1.6]
                )
            elif name == _LEFT and i >= 3:
                pos, direction = (
                    ((-3, 21, 14), (7, -14, 19))
                    if i < 5
                    else ((-3, 27, 17), (17, -9, 16))
                )
            elif name == _RIGHT and i in (3, 4):
                pos, direction = (0, 17, 11), (-2, 4, 25)
            elif name in _WINDUP and i == 1:
                pos, direction = (4, 48, 14), (8, 0, -24)
            elif name == _CHARGE and i == 3:
                pos, direction = (1, 46, 19), (5, -18, -16)
            else:
                continue
            grip = palm("Right", pos)
            axis = unit(np.array(direction, dtype=float))
        tracks["Sword", "translation"][i] = grip / px
        tracks["Sword", "rotation"][i] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        cloud = hull(ref, name, i)
        if cloud is not None:
            refine(actor, tracks, i, px, cloud, False, False, preserve_hands=True)

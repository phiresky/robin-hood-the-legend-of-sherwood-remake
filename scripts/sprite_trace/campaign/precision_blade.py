"""Fit greatsword paths and pole contacts in reactions and recoveries."""

import numpy as np
from armfit import align, unit
from refine_guards import hull, refine
from refine_soldiers import world
from repair_cast import tracks_for
from repair_mounted import _dimensions, _hand
from repair_soldiers import trace
from scipy.spatial.transform import Rotation

_FALL = {"FallingBackUpright", "FallingBackSword"}
_DIE = {"DyingUpright", "DyingSword"}
_CHOKE = {"BeingStrangled", "Placeholder155"}
_LEAN = "LeaningOut"
_IN = "TransitionWaitingAlertedLeaningOut"
_OUT = "TransitionLeaningOutWaitingAlerted"
_RISE = "StandingUpSword"
_POINT = "Pointing"
_NET = "WriggleUnderNet"
_SOLDIER = _FALL | _DIE | _CHOKE | {_LEAN, _IN, _OUT, _POINT, _NET, "FallingInHole"}
_GUARD = _FALL | _DIE | _CHOKE | {"StandingUp", _RISE, "FallingInHole", _NET}
_OFFICER = {_RISE, "DyingSword", "Rolling"}


def select(bank, actions):
    if bank.startswith("Soldier B"):
        return actions & _SOLDIER, repair, (_LEAN,)
    if bank.startswith("Guard B"):
        return actions & _GUARD, repair, ()
    return (
        actions & _OFFICER if bank.startswith(("Officer", "Officier B")) else set(),
        repair,
        (),
    )


def rotation(axis):
    return Rotation.from_matrix(align([0, 1, 0], axis)).as_quat()


def blade(action, i):
    # The sword rests along the ground behind the helmet during the struggle.
    if action == _NET:
        return (0, 10, -7), (-3, -8, -34)
    if action in _FALL and i == 6:
        return (-1, 10, -7), (-4, -8, -34)
    if action in _DIE and i >= 6:
        return (1, 5, 10), (10, -3, 34)
    if action == _POINT and 3 <= i <= 5:
        i = 2
    if action == _OUT:
        i = 3 - i
        action = _IN
    if action == _IN and i == 1:
        return (-7, 34, 13), (27, -18, 1)
    row = trace("Soldier B", action)[i]
    return row[:3], row[3:]


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    action = clip.name
    n = len(clip.extras["frames"])
    soldier = bank.startswith("Soldier B")
    guard = bank.startswith("Guard B")
    if soldier and action in (_IN, _OUT):
        lean = tracks_for(actor, next(c for c in actor.a.animations if c.name == _LEAN))
        for key in tracks.keys() & lean.keys():
            tracks[key][3 if action == _IN else 0] = lean[key][0]
    for i in range(n):
        pose = world(actor, tracks, i)

        def hand(side, v, k=i, m=pose):
            return _hand(actor, bind, m, h, tracks, k, side, np.asarray(v) / px) * px

        if guard:
            # The left hand follows the shaft as the guard falls. The right
            # hand is free to brace on the ground until the last recovery poses.
            center = tracks["Pole", "translation"][i] * px
            axis = Rotation.from_quat(tracks["Pole", "rotation"][i]).apply([0, 1, 0])
            shoulder = pose[actor.names["LeftArm"], :3, 3] * px
            wrist = pose[actor.names["LeftHand"], :3, 3] * px
            nearest = np.clip((0.7 * wrist + 0.3 * shoulder - center) @ axis, -22, 27)
            goal = center + nearest * axis
            palm = hand("Left", goal)
            # When the shaft swings low, pivot about the supporting hand.
            # The butt and head extend different distances from the origin.
            scale = tracks["Pole", "scale"][i, 1]
            span = 31 * scale + nearest if axis[1] > 0 else 41 * scale - nearest
            limit = max(0, (palm[1] - 1) / span)
            if abs(axis[1]) > limit:
                horizontal = unit(axis[[0, 2]]) * np.sqrt(1 - limit**2)
                axis = np.array(
                    [horizontal[0], np.copysign(limit, axis[1]), horizontal[1]]
                )
                tracks["Pole", "rotation"][i] = rotation(axis)
            center = palm - nearest * axis
            tracks["Pole", "translation"][i] = center / px
            if action == _RISE and i >= 5:
                hand("Right", center + (nearest - 15) * axis)
        elif soldier:
            grip, direction = blade(action, i)
            grip = np.asarray(grip, dtype=float)
            axis = unit(np.asarray(direction, dtype=float))
            # The blade swings into the right hand as the left shades his eyes.
            single = (
                action == _LEAN
                or (action == _IN and i >= 2)
                or (action == _OUT and i <= 1)
            )
            if action == _POINT and 3 <= i <= 5:
                grip = hand("Left", grip)
                hand("Right", (-8, 44, 22) if i == 4 else (-7, 36, 17))
            elif single:
                grip = hand("Right", grip)
                if (
                    action == _LEAN
                    or (action == _IN and i == 3)
                    or (action == _OUT and i == 0)
                ):
                    hand("Left", (7, 45, 29))
            else:
                for side, sign in (("Left", 1), ("Right", -1)):
                    offset = sign * 2.15 * axis
                    grip = hand(side, grip + offset) - offset
            tracks["Sword", "translation"][i] = grip / px
            tracks["Sword", "rotation"][i] = rotation(axis)
            tracks["Sword", "scale"][i] = 1
            if action in _CHOKE:
                hand("Left", grip + 2.15 * axis)
        else:
            if action == "Rolling":
                # Keep the sheathed blade alongside the tucked body as it rolls.
                axis = unit(
                    np.array(
                        [(0, 0, -1), (0, -1, -0.5), (0, 0, 1), (0, 1, 0.5)][i],
                        dtype=float,
                    )
                )
                hip = pose[actor.names["Hips"], :3, 3] * px
                mount = hip + np.array([6, 0, 0]) + 6 * axis
                mount[1] = max(mount[1], 2 + 26 * axis[1], 2 - 9 * axis[1])
                tracks["Scabbard", "translation"][i] = mount / px
                tracks["Scabbard", "rotation"][i] = rotation(axis)
                tracks["Sword", "translation"][i] = (mount + 3 * axis) / px
                tracks["Sword", "rotation"][i] = rotation(-axis)
                continue
            if action == "DyingSword":
                if i == 1:
                    tracks["Sword", "scale"][i] = 0
                if i:
                    continue
                target, tip = (1, 35, 12), (9, 60, 15)
            elif i == 0:
                target, tip = (2, 10, -7), (12, 11, -36)
            elif i in (5, 6):
                target, tip = (
                    ((8, 32, 14), (22, 57, 9))
                    if i == 5
                    else ((5, 33, 16), (30, 47, 15))
                )
            else:
                continue
            grip = hand("Right", target)
            tracks["Sword", "translation"][i] = grip / px
            tracks["Sword", "rotation"][i] = rotation(unit(tip - grip))
        ref = bank[:-2] + ("02" if bank.startswith("Officer") else "00")
        cloud = hull(ref, action, i)
        if cloud is not None:
            refine(actor, tracks, i, px, cloud, False, False, preserve_hands=True)
    if soldier and action == _IN:
        # Start transferring weight while the sword is still travelling.
        # Fitting the knees independently delayed the step until the last key.
        for (bone, kind), track in tracks.items():
            if kind == "rotation" and bone.endswith(("Leg", "ToeBase", "Foot")):
                end = track[3] if track[2] @ track[3] >= 0 else -track[3]
                q = 0.56 * track[2] + 0.44 * end
                track[2] = q / np.linalg.norm(q)

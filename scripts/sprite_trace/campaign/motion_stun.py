"""Soldier reactions with the weapon supported through the recovery."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from motion_soldier import _legs
from refine_guards import hull, refine
from refine_soldiers import world
from repair_mounted import _dimensions, _hand
from repair_soldiers import trace

WASP = "GettingFreeFromWasp"
HOLE = "FallingInHole"
STUN = "BeingStunnedSword"
RISE = "StandingUp"

# Shield center, normal yaw, pitch and roll, and the swatting palm.
_SWAT = (
    ((10, 30, 7, 49, -13, 28), (1, 32, 8)),
    ((8, 30, 15, 34, -23, 27), (-1, 37, 8)),
    ((1, 28, 18, 3, -32, 7), (-1, 49, -5)),
    ((10, 30, 11, 49, -16, 23), (-9, 49, 6)),
    ((17, 25, 4, 134, 6, 16), (-6, 45, 11)),
    ((16, 23, 1, 145, 5, 8), (-10, 36, 14)),
)
# The rear foot lifts and comes forward before the descent.
_RUN = (
    ((-3, 13, 3), (4, 7, -13)),
    ((-4, 9, 12), (5, 7, -11)),
    ((-5, 5, 11), (5, 7, -8)),
    ((-5, 5, 7), (5, 6, -6)),
    ((-5, 5, 4), (4, 5, -4)),
)
# Distinguish the sword point from the guard while the blade reverses
# across the shoulder. The left hand supports the body on the ground.
_RISE = (
    ((-1, 12, -7), (-3, -7, -34), (10, 9, -10)),
    ((-6, 16, -2), (24, 2, -23), (11, 4, -12)),
    ((-15, 22, 5), (24, 17, -18), (13, 4, -8)),
    ((-25, 19, 0), (13, 32, -3), (12, 4, -7)),
    ((-27, 24, -15), (2, 35, 3), (12, 15, -9)),
    ((-22, 40, -15), (24, 25, -1), (19, 31, 6)),
    ((-9, 52, -11), (28, 5, -21), (14, 49, 3)),
    ((3, 54, -8), (7, -4, -34), (8, 52, -3)),
    ((3, 49, 8), (3, 25, -24), (7, 47, 10)),
    ((0, 36, 13), (0, 34, 6), (4, 38, 12)),
)
_FEET = (
    ((-4, 5, 4), (7, 5, -3)),
    ((-4, 5, 5), (9, 6, -9)),
    ((-4, 5, 3), (7, 6, -8)),
    ((-3, 5, 1), (5, 5, -6)),
    ((-3, 5, 0), (3, 5, 0)),
)


def select(bank, actions):
    target = (
        {WASP, HOLE}
        if bank.startswith("Soldier A")
        else {STUN, RISE}
        if bank.startswith("Soldier B")
        else set()
    )
    return actions & target, repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    action = clip.name
    for i in range(len(clip.extras["frames"])):
        if action == HOLE:
            _legs(actor, tracks, i, bind, px, _RUN[i])
            shield = (11, 26, 2, 106, -7, (53, 48, 40, 31, 17)[i])
            right = (5, 31, 8)
        elif action == WASP:
            _legs(
                actor,
                tracks,
                i,
                bind,
                px,
                ((-6, 5, 0), (6, 5 if i < 5 else 11, 0 if i < 5 else 7)),
            )
            shield, right = _SWAT[i]
        elif action == STUN:
            _legs(actor, tracks, i, bind, px, ((-6, 5, -10), (5, 5, 5)))
        elif i in (3, 4):
            _legs(
                actor,
                tracks,
                i,
                bind,
                px,
                (((-6, 5, 14), (6, 5, 7)) if i == 3 else ((-5, 5, 2), (7, 5, -4))),
            )
        elif i >= 5:
            tracks["Hips", "translation"][i, 1] = (25, 28, 29, 30, 31)[i - 5] * 100 / px
            _legs(actor, tracks, i, bind, px, _FEET[i - 5])
        m = world(actor, tracks, i)

        def hand(side, v, k=i, pose=m):
            return _hand(actor, bind, pose, h, tracks, k, side, np.asarray(v) / px) * px

        if action in (WASP, HOLE):
            x, y, z, yaw, pitch, roll = shield
            q = Rotation.from_euler("YXZ", [yaw, pitch, roll], degrees=True)
            hand("Left", np.array([x, y, z]) + px * q.apply([0, 0.076, -0.073]))
            palm = hand("Right", right)
            sheath = unit(np.array([0.22, 1, 0.61]))
            grip = m[actor.names["Hips"], :3, 3] * px + np.array([5, 1, 6])
            if action == HOLE or i == 0:
                grip = palm
            axis = -sheath
            tracks["Scabbard", "translation"][i] = (grip - 2 * sheath) / px
            tracks["Scabbard", "rotation"][i] = Rotation.from_matrix(
                align([0, 1, 0], sheath)
            ).as_quat()
        else:
            if action == RISE:
                grip, axis, free = _RISE[i]
                axis = unit(np.asarray(axis))
                grip = np.asarray(grip)
            else:
                row = trace("Soldier B", action)[i]
                grip, axis = row[:3], unit(row[3:])
            if action == STUN or i >= 7:
                for side, sign in (("Left", 1), ("Right", -1)):
                    offset = sign * 2.15 * axis
                    grip = hand(side, grip + offset) - offset
            else:
                hand("Left", free)
                grip = hand("Right", grip)
        tracks["Sword", "translation"][i] = grip / px
        tracks["Sword", "rotation"][i] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        target = hull(bank[:-2] + "00", action, i)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
        if action in (WASP, HOLE):
            wrist = world(actor, tracks, i)[actor.names["LeftHand"], :3, 3]
            tracks["Shield", "rotation"][i] = q.as_quat()
            tracks["Shield", "translation"][i] = wrist - q.apply([0, 0.045, 0])
        if action == RISE:
            # At the overhead catch, fitting forearms independently in world
            # space can add a half-turn of twist. Bend relative to each elbow.
            for side in ("Left", "Right"):
                fore, hand_index = (actor.names[side + j] for j in ("ForeArm", "Hand"))
                axis = unit(actor.nodes[hand_index].translation)
                rot = tracks[side + "ForeArm", "rotation"][i]
                rest = Rotation.from_quat(actor.nodes[fore].rotation or [0, 0, 0, 1])
                bend = align(rest.apply(axis), Rotation.from_quat(rot).apply(axis))
                rot[:] = (Rotation.from_matrix(bend) * rest).as_quat()
            if i < 3:
                tracks["Hips", "translation"][i, 1] += 1.35 * 100 / px
                tracks["Sword", "translation"][i, 1] += 1.35 / px

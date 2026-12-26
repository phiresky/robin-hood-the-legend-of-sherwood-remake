"""Reconstruct the shield at the soldier's side and during his rise."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from motion_soldier import _legs
from refine_guards import hull, refine
from refine_soldiers import world
from repair_cast import tracks_for
from repair_mounted import _dimensions, _hand

ALERT = {"WaitingAlerted", "LookingRightAlerted", "GatheringSoldiers"}
RISE = "StandingUpSword"

# Center and YXZ orientation of the shield in the side and front views.
_SHIELD = (
    (10, 10, 2, 106, -5, 65),
    (12, 9, 2, 93, -10, 57),
    (14, 11, 5, 92, -8, 58),
    (13, 11, 11, 109, 0, 46),
    (10, 19, 19, 62, -5, 31),
    (10, 24, 19, 60, -7, 26),
    (9, 30, 16, 54, -5, 16),
)
# During the roll the blade is mostly foreshortened. Its tip can still
# be located on opposite sides in the front and back facings.
_SWORD = (
    ((-8, 11, -4), (11, 16, -24)),
    ((-8, 12, -6), (10, 16, -24)),
    ((-11, 4, -10), (-13, 3, 14)),
    ((-11, 4, -7), (-13, 3, 17)),
    ((-14, 6, 3), (-17, 2, 27)),
    ((-15, 13, 11), (-17, 15, 35)),
    ((-12, 25, 15), (-12, 36, 37)),
)


def select(bank, actions):
    return (
        actions.intersection(ALERT | {RISE}) if bank.startswith("Soldier A") else set(),
        repair,
        ("WaitingSword",),
    )


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    rise = clip.name == RISE
    if rise:
        ready = tracks_for(
            actor, next(c for c in actor.a.animations if c.name == "WaitingSword")
        )
    for i in range(len(clip.extras["frames"])):
        if rise and i == 7:
            for path in tracks.keys() & ready.keys():
                tracks[path][i] = ready[path][0]
            continue
        if rise:
            if i in (3, 4, 5):
                tracks["Hips", "translation"][i, 1] -= (6 if i == 3 else 3) * 100 / px
                mat = world(actor, tracks, i)
                parent = mat[actor.names["Spine01"], :3, :3]
                joint = mat[actor.names["Spine02"], :3, :3]
                turn = Rotation.from_euler(
                    "zyx", [12, -24, 23 if i != 3 else 16], degrees=True
                )
                tracks["Spine02", "rotation"][i] = Rotation.from_matrix(
                    np.linalg.solve(parent, turn.as_matrix() @ joint)
                ).as_quat()
            if i >= 3:
                feet = (
                    ((-7, 5, 20), (9, 6, 16)),
                    ((-7, 5, 10), (7, 5, 14)),
                    ((-7, 5, 14), (7, 5, 10)),
                    ((-6, 5, 13), (6, 6, 0)),
                )[i - 3]
                _legs(actor, tracks, i, bind, px, feet)
            x, y, z, yaw, pitch, roll = _SHIELD[i]
            grip, tip = np.array(_SWORD[i])
            axis = unit(tip - grip)
        else:
            _legs(actor, tracks, i, bind, px, ((-6, 5, 0), (6, 5, 0)))
            q = tracks["Spine02", "rotation"][i]
            q[:] = (Rotation.from_quat(q) * Rotation.from_euler("x", 0.26)).as_quat()
            m = world(actor, tracks, i)
            for side, sign in (("Right", -1), ("Left", 1)):
                q = tracks[side + "Foot", "rotation"][i]
                r = Rotation.from_euler("y", sign * 27, degrees=True).as_matrix()
                q[:] = Rotation.from_matrix(
                    np.linalg.solve(
                        m[actor.names[side + "Leg"], :3, :3],
                        r @ bind[actor.names[side + "Foot"], :3, :3],
                    )
                ).as_quat()
            x, y, z, yaw, pitch, roll = (11.5, 26, 4, 103, -7, 34)
            grip = np.array([5, 31, 8])
        m = world(actor, tracks, i)
        q = Rotation.from_euler("YXZ", [yaw, pitch, roll], degrees=True)
        target = np.array([x, y, z]) / px + q.apply([0, 0.076, -0.073])
        _hand(actor, bind, m, h, tracks, i, "Left", target)
        palm = _hand(actor, bind, m, h, tracks, i, "Right", grip / px)
        if rise:
            tracks["Sword", "translation"][i] = palm
            tracks["Sword", "rotation"][i] = Rotation.from_matrix(
                align([0, 1, 0], axis)
            ).as_quat()
        else:
            sheath = unit(np.array([0, 1, 0.65]))
            tracks["Scabbard", "translation"][i] = palm - 2 * sheath / px
            tracks["Scabbard", "rotation"][i] = Rotation.from_matrix(
                align([0, 1, 0], sheath)
            ).as_quat()
            tracks["Sword", "translation"][i] = palm
            tracks["Sword", "rotation"][i] = Rotation.from_matrix(
                align([0, 1, 0], -sheath)
            ).as_quat()
        target = hull("Soldier A00", clip.name, i)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
        m = world(actor, tracks, i)
        if rise:
            sheath = unit(
                np.array(
                    [
                        (0, 0.1, -1),
                        (0, 0.18, -1),
                        (0, 0.28, -1),
                        (-0.28, 0.35, -1),
                        (-0.81, 0.69, -0.2),
                        (-0.28, 1, 0.8),
                        (0, 1, 0.85),
                    ][i]
                )
            )
            tracks["Scabbard", "translation"][i] = (
                m[actor.names["Hips"], :3, 3] + np.array([6, 1, 1]) / px
            )
            tracks["Scabbard", "rotation"][i] = Rotation.from_matrix(
                align([0, 1, 0], sheath)
            ).as_quat()
        wrist = m[actor.names["LeftHand"], :3, 3]
        tracks["Shield", "rotation"][i] = q.as_quat()
        tracks["Shield", "translation"][i] = wrist - q.apply([0, 0.045, 0])

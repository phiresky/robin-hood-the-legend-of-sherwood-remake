"""Refit the net pickup around a low lunge with equipment in the left hand."""

import numpy as np
from scipy.spatial.transform import Rotation

from refine_guards import hull, refine
from repair_cast import tracks_for
from repair_mounted import _dimensions
from repair_ranged import _arm, _bow
from revisit_nobles import _body

# Center and rotation vector of the curved stave fitted against all 16 views.
BOW = [
    (9.42, 22.05, 8.09, 1.051, -0.031, 0.638),
    (12.08, 17.59, 10.46, 0.954, 0.142, 0.696),
    (12.93, 12.62, 13.27, 1.066, 0.435, 0.487),
    (6.77, 12.09, 22.76, 1.054, -0.042, 0.709),
    (6.60, 12.16, 22.67, 1.104, -0.125, 0.659),
    (6.47, 12.67, 20.85, 0.999, -0.173, 0.747),
    (10.01, 13.17, 13.71, 0.990, -0.084, 0.867),
    (12.08, 17.59, 10.46, 0.954, 0.142, 0.696),
]
SHIELD = [
    (10, 30, 7, 43, 20),
    (12, 23, 10, 57, 20),
    (13, 19, 14, 68, 16),
    (10, 18, 16, 70, 19),
    (10, 18, 16, 70, 19),
    (10, 18, 16, 70, 19),
    (13, 19, 14, 68, 16),
    (12, 23, 10, 57, 20),
]
HAND = [
    (-7, 25, 8),
    (-2, 20, 10),
    (0, 11, 26),
    (-2, 9, 35),
    (-2, 9, 35),
    (-3, 12, 29),
    (-2, 17, 14),
    (-2, 20, 10),
]
POSE = [
    (27, 0.46, 0.12, (5, -6), (5, 7)),
    (24, 0.74, 0.15, (5, -4), (5, 7)),
    (20, 1.01, 0.26, (5, -6), (5, 7)),
    (19, 1.17, 0.43, (8, -11), (5, 4)),
]


def select(bank, actions):
    return (
        actions & {"TakingNet"} if bank.startswith(("Archer", "Soldier A")) else set(),
        repair,
        ("WaitingUpright",),
    )


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    archer = bank.startswith("Archer")
    if archer:
        idle = tracks_for(
            actor, next(c for c in actor.a.animations if c.name == "WaitingUpright")
        )
        neutral = actor.transforms({key: v[0] for key, v in idle.items()})
        spine = actor.names["Spine02"]
    for i, phase in enumerate((0, 1, 2, 3, 3, 3, 2, 1)):
        _body(actor, tracks, i, bind, px, POSE[phase])
        depth = (4, 6, 9, 13)[phase]
        tracks["Hips", "translation"][i, 2] += depth * 100 / px
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        _arm(actor, tracks, m, bind, h, i, "Right", np.array(HAND[i]) / px)
        if archer:
            x, y, z, *rot = BOW[i]
            grip = _arm(actor, tracks, m, bind, h, i, "Left", np.array([x, y, z]) / px)
            _bow(tracks, i, h, grip, Rotation.from_rotvec(rot).as_matrix(), None)
        else:
            x, y, z, yaw, roll = SHIELD[i]
            q = Rotation.from_euler("YXZ", [yaw, -5, roll], degrees=True)
            palm = np.array([x, y, z]) / px + q.apply([0, 0.076, -0.073])
            _arm(actor, tracks, m, bind, h, i, "Left", palm)
            tracks["Shield", "rotation"][i] = q.as_quat()
        target = hull(bank[:-2] + "00", clip.name, i)
        if target is not None:
            refine(actor, tracks, i, px, target, False, False, preserve_hands=True)
        m = actor.transforms({key: v[i] for key, v in tracks.items()})
        if archer:
            # The quiver follows the upper back as the legs flex and the
            # archer reaches forward. The net is a separate animated object.
            change = m[spine] @ np.linalg.inv(neutral[spine])
            tracks["Quiver", "translation"][i] = (
                change[:3, :3] @ idle["Quiver", "translation"][0] + change[:3, 3]
            )
            tracks["Quiver", "rotation"][i] = (
                Rotation.from_matrix(change[:3, :3])
                * Rotation.from_quat(idle["Quiver", "rotation"][0])
            ).as_quat()
        else:
            tracks["Shield", "translation"][i] = m[
                actor.names["LeftHand"], :3, 3
            ] - q.apply([0, 0.045, 0])
            # The sword stays sheathed as the shield sweeps forward.
            # Keep the hilt riding the belt through the full crouch.
            belt = m[actor.names["Hips"], :3, 3] + np.array([6, 1, 2]) / px
            angle = (0.72, 0.86, 0.98, 1.07)[phase]
            sheath = Rotation.from_euler("x", angle)
            tracks["Scabbard", "translation"][i] = belt
            tracks["Scabbard", "rotation"][i] = sheath.as_quat()
            tracks["Sword", "translation"][i] = belt + sheath.apply([0, 3 / px, 0])
            tracks["Sword", "rotation"][i] = (
                sheath * Rotation.from_euler("z", np.pi)
            ).as_quat()

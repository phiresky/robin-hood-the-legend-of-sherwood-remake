"""Reconstruct the shield parry and restore polearms in fallen poses."""

import numpy as np
from armfit import align, arm_pose, unit
from motion_archer_melee import _steady
from refine_soldiers import world
from repair_cast import tracks_for
from repair_guards import observations
from repair_mounted import _dimensions, _hand
from scipy.spatial.transform import Rotation

_SOLDIER_HOLDS = {
    "BeingDead",
    "BeingDeadSword",
    "BeingUnconscious",
    "BeingUnconsciousSword",
}
_DYING = {"DyingSword", "DyingUpright"}


def select(bank, actions):
    if bank.startswith("Guard A"):
        return (
            actions
            & {
                "BeingUnconscious",
                "BeingUnconsciousSword",
                "BeingDeadFallenBackSword",
                "Placeholder155",
            },
            _guard,
            ("StandingUp",),
        )
    if bank.startswith("Soldier A"):
        return (
            actions & (_SOLDIER_HOLDS | _DYING | set(_PATHS) | _GAIT),
            _soldier,
            ("WaitingSword",),
        )
    return set(), None, ()


def _reference(actor, name):
    return tracks_for(actor, next(c for c in actor.a.animations if c.name == name))


def _guard(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    if clip.name == "Placeholder155":
        # The hand stays near the center throughout the overhead flourish.
        # A downward shift on the shaft would drive its butt through the floor.
        for i, (center, axis, *_) in enumerate(observations("Guard A00", clip.name)):
            if axis[1] < 0:
                axis = -axis
            m = world(actor, tracks, i)
            q = Rotation.from_matrix(
                align(np.array([0.0, 1.0, 0.0]), axis)
            ) * Rotation.from_euler("y", 90, degrees=True)
            palm = _hand(actor, bind, m, h, tracks, i, "Right", center / px)
            tracks["Pole", "rotation"][i] = q.as_quat()
            tracks["Pole", "translation"][i] = palm - 5 * axis / px
        return
    # Carry the first recovery pose into the unconscious hold.
    ref = _reference(actor, "StandingUp")
    for kind in ("rotation", "scale", "translation"):
        key = ("Pole", kind)
        if key not in tracks:
            tracks[key] = np.tile(ref[key][0], (n + 1, 1))
        tracks[key][n - 1] = ref[key][0]
    if clip.name.startswith("BeingUnconscious"):
        return
    # The butt rises off the floor while the head settles beside his helmet.
    center = np.array([-2.53, 9.17, -9.15])
    axis = unit(np.array([-0.09, -0.14, -0.99]))
    face = np.array([0.0, 1.0, 0.0])
    normal = unit(np.cross(face, axis))
    q = Rotation.from_matrix(np.column_stack((np.cross(axis, normal), axis, normal)))
    tracks["Pole", "rotation"][n - 1] = q.as_quat()
    tracks["Pole", "translation"][n - 1] = (center - 5 * axis) / px


# Center of the shield face in sprite pixels and YXZ rotation in degrees.
_RAISE = (
    (6, 32, 8, 35, 0, 13),
    (3, 35, 12, 23, 19, -9),
    (1, 34, 16, 10, 12, -16),
    (0, 31, 19, 4, 0, -13),
)
_PARRY = (
    (-5, 30, 19, 29, -22, -32),
    (-7, 43, 15, 42, -56, -70),
    (-7, 43, 15, 42, -56, -70),
    (20, 41, -2, 116, -16, -31),
    (12, 41, 12, 66, -43, 12),
)
_PATHS = {
    "RaisingShield": _RAISE,
    "WaitingShield": _RAISE[-1:],
    "LoweringShield": _RAISE[::-1],
    "ParryingShield": _PARRY,
}
_GAIT = {
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
}


def _soldier(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    name = clip.name
    if name in _PATHS:
        poses = _PATHS[name]
        if len(poses) != n:
            raise ValueError(f"{bank}/{name} shield timing mismatch")
    elif name in _GAIT:
        poses = [(10, 31, 13, 65, -5, -20)] * n
    elif name in _DYING or name.startswith("BeingDead"):
        poses = [
            (14, 24, 4, 96, -14, 12),
            (18, 14, 10, 95, -30, 10),
            (19, 7, 18, 95, -39, 8),
            (10, 2, 24, 34, -86, 4),
        ][-n:]
    else:
        poses = [(12, 9, -3, 95, 21, -40)]
    for kind in ("rotation", "scale", "translation"):
        key = ("Shield", kind)
        if key not in tracks:
            tracks[key] = np.tile(_reference(actor, "WaitingSword")[key][0], (n + 1, 1))
    for k, row in enumerate(poses, n - len(poses)):
        m = world(actor, tracks, k)
        center = np.array(row[:3], dtype=float)
        if name in _GAIT:
            center += m[actor.names["LeftArm"], :3, 3] * px - [6, 40, -1]
        q = Rotation.from_euler("YXZ", row[3:], degrees=True)
        grip = q.apply([0, 0.045, -0.104])
        if name in _GAIT or name in _PATHS:
            palm = _hand(actor, bind, m, h, tracks, k, "Left", center / px + grip)
            center = (palm - grip) * px
            if name == "ParryingShield":
                # During the overhead sweep his elbow comes up and out. A
                # downwards pole flips the forearm at the shoulder crossing.
                pole = np.array([1.5, 1.0, -1.0])
                for (j, kind), mat in arm_pose(
                    actor, m, bind, h, "Left", palm, pole
                ).items():
                    tracks[actor.nodes[j].name, kind][k] = Rotation.from_matrix(
                        mat
                    ).as_quat()
        tracks["Shield", "scale"][k] = 1
        tracks["Shield", "rotation"][k] = q.as_quat()
        tracks["Shield", "translation"][k] = center / px - q.apply([0, 0, 0.063])
    if name == "ParryingShield":
        # Distribute twist around the held overhead pose.
        _steady(actor, tracks, "Left", (1, None, 1, 1))

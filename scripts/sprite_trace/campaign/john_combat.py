"""Shared combat stance, shaft contacts and pose tables for Little John."""

import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from forest_gait import place
from guard_restore_ik import arm, corrections, unit
from john_gait import JOINTS, SIDES, SOLES
from john_restore_playback import align, geometry

# Ankle XYZ, rotation vector from a level sole, and toe flexion. The rear
# heel is up with the ball of the foot planted across the combat stance.
BOOTS = (
    (3.72, 7.106626, -8.39, 14.654481, 9.780102, 0.0174022, 20.36),
    (-4.43, 6.18032, 7.0, 0.0, -12.7, 0.0, 0.0),
)


def controls(path, *, count, columns, staff):
    data = json.loads(Path(path).with_suffix(".json").read_bytes())

    def checked(values, shape):
        x = np.asarray(values, dtype=float)
        if x.shape != shape or not np.isfinite(x).all():
            raise ValueError(f"Expected finite control data of shape {shape}")
        return x

    return (
        checked(data["origin"], (3,)),
        checked(data["staff"], (staff, 6)),
        checked(data["stance"], (count, columns)),
        {
            name: checked(data["rotations"][name], (count, 3))
            for name in ("Hips", *JOINTS)
        },
    )


def plant(actor, tracks, world, px, knees):
    bind = actor.transforms()
    for i, side in enumerate(SIDES):
        boot = BOOTS[i]
        foot = np.tile(boot[:6], (len(world), 1))
        values = np.column_stack((foot, knees[:, i], np.full(len(world), boot[6])))
        level = Rotation.from_rotvec(SOLES[side]).as_matrix()
        place(actor, bind, world, px, side, values, tracks, level=level)


def lock_hand(actor, tracks, world, px, side, station):
    """Keep the thumb along the shaft and follow the grip measured along it."""
    staff = world[:, actor.names["Staff"]]
    direction = unit(staff[:, :3, 1])
    point = staff[:, :3, 3] * px + np.asarray(station)[..., None] * direction
    nodes, anchors, bases, _ = arm(actor, side, world, px)
    center, axis = geometry(actor, side)
    pose = align(anchors, bases, center, axis, point, direction)
    for node, change in corrections(nodes, bases, pose):
        key = (actor.nodes[node].name, "rotation")
        q = Rotation.from_quat(tracks[key])
        tracks[key] = (q * Rotation.from_rotvec(change)).as_quat()

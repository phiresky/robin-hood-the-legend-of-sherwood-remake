"""Shared combat stance, shaft contacts and pose tables for Little John."""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

from forest_flight import center_of_mass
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


def center(actor, world, px):
    return center_of_mass(actor, world, bow=False, quiver=False, hand="Curl2") * px


def boot_roll(side):
    """Ankle position, sole rotation and toe bend pivoting on a fixed forefoot."""
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    roll = np.asarray(data["roll"][side], dtype=float)
    if roll.shape != (9, 7) or not np.isfinite(roll).all():
        raise ValueError(f"Bad {side} boot support table")
    return CubicSpline(roll[:, 3], roll)


def blend(x, y, weight, samples):
    """Limit overshoot while allowing the joints to carry through a held key."""
    clipped = PchipInterpolator(x, y).derivative()(x)
    clipped[[0, -1]] = 0
    smooth = CubicSpline(x, y, bc_type="clamped").derivative()(x)
    slopes = weight * smooth + (1 - weight) * clipped
    return CubicHermiteSpline(x, y, slopes)(samples)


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


def lock_hand(
    actor, tracks, world, px, side, station, *, rows=slice(None), palm_offset=None
):
    """Keep the thumb along the shaft and follow the grip measured along it."""
    staff = world[:, actor.names["Staff"]]
    direction = unit(staff[:, :3, 1])
    point = staff[:, :3, 3] * px + np.asarray(station)[..., None] * direction
    nodes, anchors, bases, _ = arm(actor, side, world, px)
    center, axis = geometry(actor, side, palm_offset=palm_offset)
    if center.ndim == 2:
        center = center[rows]
    pose = align(anchors[rows], bases[rows], center, axis, point[rows], direction[rows])
    for node, change in corrections(nodes, bases[rows], pose):
        key = (actor.nodes[node].name, "rotation")
        q = Rotation.from_quat(tracks[key][rows])
        tracks[key][rows] = (q * Rotation.from_rotvec(change)).as_quat()

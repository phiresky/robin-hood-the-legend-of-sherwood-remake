"""Joint-space solves for the two different ways the guards fall forward."""

import numpy as np
from guard_restore_hand import palm_frame
from guard_restore_ik import (
    apply,
    arm,
    contact,
    corrections,
    exp,
    fit,
    norm,
    transpose,
    turn,
    unit,
)
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def basis(axis, guide):
    """Make a right-handed frame about a bone given its bending plane."""
    normal = unit(np.cross(axis, guide))
    if (norm(normal) < 0.99).any():
        raise ValueError("Degenerate arm plane")
    return np.stack((axis, np.cross(normal, axis), normal), axis=-1)


def elbow(origin, target, upper, lower, guide, swivel=0):
    """Choose one point on the intersection of two bone-length spheres."""
    axis = unit(target - origin)
    distance = norm(target - origin)
    if np.any((distance >= upper + lower) | (distance <= abs(upper - lower))):
        raise ValueError("Unreachable guard arm target")
    p = (upper**2 - lower**2 + distance**2) / (2 * distance)
    center = origin + axis * p
    radial = basis(axis, guide - center)[:, :, 1]
    away = apply(exp(np.deg2rad(swivel) * axis), radial)
    return center + away * np.sqrt(upper**2 - p**2)


def correct(actor, tracks, keys, nodes, bases, pose, *, shoulder=False):
    for node, delta in corrections(nodes, bases, pose):
        if not shoulder and node == nodes[0]:
            continue
        values = tracks[actor.nodes[node].name, "rotation"]
        values[keys] = (
            Rotation.from_quat(values[keys]) * Rotation.from_rotvec(delta)
        ).as_quat()


def reach(actor, tracks, keys, side, px, guide, *, palms=None, grip=None):
    """Pose a resting palm or a closed fist without scaling any bone.

    Open palms continue the forearm to the floor. Closed fists rotate about
    the pole. Solve their wrist positions first, then the elbows.
    """
    world = world_matrices(actor, tracks)[keys]
    nodes, anchors, bases, _ = arm(actor, side, world, px)
    bind = actor.transforms()[nodes]
    frame = bind[:, :3, :3]
    frame = frame / np.linalg.norm(frame, axis=1, keepdims=True)
    upper, fore = np.diff(bind[1:, :3, 3] * px, axis=0)
    origin = anchors[:, 1]
    palm = palm_frame(side)
    length = np.linalg.norm(fore)
    if grip is None:
        # The dominant skin centroid of the open palm in wrist coordinates.
        center = palm @ [-1.0, -4.73, 0.8]
        target = np.asarray(palms)
        length += np.linalg.norm(center)
        swivel = 0
    else:
        station, roll, swivel = grip
        direction, marker, _ = contact(actor, side, world, px)
        shaft = world[:, actor.names["Pole"], :3, 3] * px
        center = apply(frame[3] @ transpose(bases[:, 3]), marker - anchors[:, 3])
        hand = exp(np.deg2rad(roll) * direction) @ exp(
            turn(palm[None, :, 2], direction)
        )
        target = shaft + station * direction - apply(hand, center)
    joint = elbow(
        origin, target, np.linalg.norm(upper), length, np.asarray(guide), swivel
    )
    u = unit(joint - origin)
    v = unit(target - joint)
    arm_basis = basis(u, v) @ basis(unit(upper), [0, 0, 1]).T
    if grip is None:
        normal = [0, -1 if side == "Left" else 1, 0]
        # Roll about the long axis so the palm lies flat against the ground.
        resting = basis(v, normal)
        bent = exp(turn(arm_basis @ unit(fore), v)) @ arm_basis
        forearm = resting @ transpose(basis(v, bent @ palm[:, 0])) @ bent
        hand = resting @ basis(unit(center), palm[:, 0]).T
    else:
        forearm = exp(turn(hand @ unit(fore), v)) @ hand
    pose = bases.copy()
    pose[:, 1:] = np.stack((arm_basis, forearm, hand), axis=1) @ frame[1:]
    correct(actor, tracks, keys, nodes, bases, pose)


def stations(actor, side, world, px):
    direction, marker, _ = contact(actor, side, world, px)
    shaft = world[:, actor.names["Pole"], :3, 3] * px
    return ((marker - shaft) * direction).sum(1)


def project(actor, tracks, keys, side, px, station, *, lock_only=True):
    """Remove residual drift without re-seeding a moving arm from scratch."""
    world = world_matrices(actor, tracks)[keys]
    nodes, anchors, bases, rest = arm(actor, side, world, px)
    direction, marker, _ = contact(actor, side, world, px)
    shaft = world[:, actor.names["Pole"], :3, 3] * px
    target = shaft + direction * np.asarray(station).reshape(-1, 1)
    center = apply(transpose(bases[:, 3]), marker - anchors[:, 3])
    bind = actor.transforms()[nodes[3], :3, :3]
    axis = unit(np.linalg.solve(bind, palm_frame(side)[:, 2]))
    if not lock_only:
        center = center.mean(0)
    pose = fit(
        anchors, bases, center, axis, target, direction, rest, keys, lock_only=lock_only
    )
    correct(actor, tracks, keys, nodes, bases, pose, shoulder=True)

"""Keep free palms off the guard pole and guide open fingers around the shaft."""

import numpy as np
from guard_restore_ik import (
    advance,
    apply,
    arm,
    corrections,
    log,
    norm,
    preserve_motion,
    skew,
    transpose,
    unit,
)
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices

# Radii along the turned shaft, guard and socket, before animated prop scale.
# The lateral halberd blade lies beyond the hand's range.
PROFILES = {
    "Guard A": np.asarray(
        [
            (-41, 0.55),
            (-40.8, 0.78),
            (-39, 0.78),
            (-38.9, 0.68),
            (18, 0.72),
            (20, 0.72),
            (20.5, 1.1),
            (20.9, 1.15),
            (21.5, 2.7),
            (22.5, 2.8),
            (22.9, 1.15),
            (23.1, 1),
            (23.5, 0.75),
            (34, 0.75),
            (34.5, 1.1),
            (41.5, 1.1),
            (42, 0.81),
            (48, 0.55),
            (53, 0.06),
        ]
    ).T,
    "Guard B": np.asarray(
        [
            (-30.78, 0.741),
            (-28.671, 0.741),
            (-28.67, 0.684),
            (26.789, 0.684),
            (26.79, 1.026),
            (27.417, 1.026),
            (27.588, 0.798),
            (30.78, 1.254),
            (39.4075, 0.8402),
            (40.812, 0.0114),
        ]
    ).T,
}


def surface(model, world, side, px):
    skin = (world[:, model.nodes] @ model.inv)[:, :, :3]
    site = model.vertices[int(side == "Right")]
    xyz = model.weights[site] @ skin.transpose(1, 3, 0, 2).reshape(
        len(model.nodes) * 4, -1
    )
    return xyz.reshape(len(site), -1, 3).transpose(1, 0, 2) * px


def cylinder(pole, pos, px, bank):
    """Return each hand vertex's radial vector and local shaft radius."""
    axis = unit(pole[:, :3, 1])
    origin = pole[:, :3, 3] * px
    scale = norm(pole[:, :3, 1])
    offset = pos - origin[:, None]
    along = (offset * axis[:, None]).sum(2)
    radial = offset - along[:, :, None] * axis[:, None]
    radius = (
        np.interp(along / scale.clip(min=1e-5), *PROFILES[bank], left=0, right=0)
        * scale
    )
    return radial, radius


def route(pole, radial, radius, anchors):
    """Find a smooth route for the whole hand on one side of the shaft.

    Each candidate is the shortest translation to a supporting plane tangent
    to the shaft. Penalize changes in this translation between adjacent keys
    so the palm cannot jump through the shaft when the nearest side changes.
    """
    n = len(pole)
    theta = np.arange(32) * 2 * np.pi / 32
    dirs = unit(
        np.cos(theta)[None, :, None] * pole[:, None, :3, 0]
        + np.sin(theta)[None, :, None] * pole[:, None, :3, 2]
    )
    reach = np.sum(norm(np.diff(anchors, axis=1))[:, 1:], axis=1)
    forward = anchors[:, 3] - anchors[:, 1]
    shift = np.maximum(0, (radius[:, :, None] + 0.4 - radial @ transpose(dirs)).max(1))
    steps = dirs * shift[:, :, None]
    stretch = np.maximum(0, norm(forward[:, None] + steps)[:, :, 0] - reach)
    score = shift**2 + stretch**2 * 5
    cost = score[0].copy()
    ids = []
    for j in range(1, len(steps)):
        transition = cost[:, None] + 17 * (
            (steps[j - 1, :, None] - steps[j, None]) ** 2
        ).sum(2)
        ids.append(transition.argmin(0))
        cost = score[j] + transition.min(0)
    path = [np.argmin(cost)]
    for pair in reversed(ids):
        path.append(pair[path[-1]])
    return steps[np.arange(n), path[::-1]]


def move(actor, tracks, nodes, bases, pose, keys, keep):
    for node, delta in corrections(nodes, bases, pose):
        key = actor.nodes[node].name, "rotation"
        values = tracks[key].copy()
        idx = keys[keep]
        values[idx] = (
            Rotation.from_quat(values[idx]) * Rotation.from_rotvec(delta[keep])
        ).as_quat()
        tracks[key] = values


def separate(actor, bank, px, side, tracks, keys, model, *, closing=False, loop=False):
    """Move a free palm away, or clear a small overlap as the fingers close."""
    if loop:
        # Keep the middle copy so both sides of the wrap see real neighbors.
        keys = np.tile(keys[:-1], 3)
    world = world_matrices(actor, {key: value[keys] for key, value in tracks.items()})
    pole = world[:, actor.names["Pole"]]
    vertices = surface(model, world, side, px)
    radial, radius = cylinder(pole, vertices, px, bank)
    distance = norm(radial)[..., 0] - radius
    if closing:
        distance = distance[1:-1]
    # A small buffer for free passes allows for interpolation between keys.
    if distance.min() > (-0.03 if closing else 0.16):
        return
    nodes, anchors, bases, _ = arm(actor, side, world, px)
    n = len(anchors)
    if closing:
        # Evaluate the fingers in the current wrist frame. Only small
        # pressure corrections are needed after the approach solve.
        local = (vertices - anchors[:, 3, None]) @ bases[:, 3]
        best = bases
        score = np.inf
    else:
        guide = route(pole, radial, radius, anchors)
    segments = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    pose = bases.copy()
    weights = np.repeat([14.0, 2.0, 1.4, 1.0], 3)
    coupling = np.tile(np.repeat([2.0, 1.0, 1.0, 0.75], 3), (n - 1, 1)) * (
        45 if closing else 240
    )
    for it in range(32 if closing else 24):
        extents = apply(pose[:, :3], segments)
        joints = np.concatenate(
            [anchors[:, :1], anchors[:, :1] + np.cumsum(extents, axis=1)], axis=1
        )
        blocks = np.tile(np.diag(weights + 1.5), (n, 1, 1))
        rhs = np.zeros((n, 12))
        preserve_motion(blocks, rhs, pose, bases, coupling, weights)
        if closing:
            pos = joints[:, 3, None] + local @ transpose(pose[:, 3])
            radial, radius = cylinder(pole, pos, px, bank)
            distance = norm(radial)[..., 0] - radius
            distance[[0, -1]] = 1
            cost = ((0.025 - distance).clip(min=0) ** 2).sum() + max(
                0.0, -0.02 - distance.min()
            ) * 8
            if cost < score:
                best = pose
                score = cost
            if distance.min() > -0.017:
                break
            frame, point = np.where(distance < 0.043)
            normals = unit(radial[frame, point])
            jac = np.cross(pos[frame, point, None, :] - joints[frame], normals[:, None])
            jac = (jac[:, :, None, :] @ pose[frame]).reshape(len(frame), 12)
            pressure = 0.65 if it < 10 else 4 if it < 24 else 20
            np.add.at(blocks, frame, jac[:, :, None] * jac[:, None, :] * pressure)
            np.add.at(
                rhs, frame, jac * ((0.043 - distance[frame, point]) * pressure)[:, None]
            )
            blocks[[0, -1]] += np.eye(12) * 1e9
        else:
            pen = anchors[:, 3] + guide - joints[:, 3]
            offset = joints[:, 3, None] - joints
            jac = -(skew(offset) @ pose).transpose(0, 2, 1, 3).reshape(n, 3, 12)
            pressure = 2 if it < 10 else 8
            blocks += transpose(jac) @ jac * pressure
            rhs += apply(transpose(jac), pen) * pressure
            # Keep the palm facing the ladder, drink or other target.
            ori = pose.transpose(0, 2, 1, 3).reshape(n, 3, 12)
            bend = log(bases[:, 3] @ transpose(pose[:, 3]))
            rhs += apply(transpose(ori), bend) * 62
            blocks += transpose(ori) @ ori * 62
        pose = advance(pose, blocks, rhs, coupling, 0.065, 0.55)
        if closing:
            pose[[0, -1]] = bases[[0, -1]]
    keep = np.arange(n)
    if closing:
        keep = keep[1:-1]
        pose = best
    elif loop:
        keep = keep[n // 3 : 2 * n // 3]
    move(actor, tracks, nodes, bases, pose, keys, keep)

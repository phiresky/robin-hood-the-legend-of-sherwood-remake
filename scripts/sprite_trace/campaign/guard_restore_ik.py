"""Fit a guard's arm chain to the original moving pole, in native pixel units."""

import numpy as np
from scipy.linalg import solveh_banded
from scipy.spatial.transform import Rotation


def norm(v):
    return np.linalg.norm(v, axis=-1, keepdims=True)


def unit(v):
    return v / norm(v).clip(min=1e-8)


def transpose(matrix):
    return matrix.swapaxes(-1, -2)


def apply(matrix, v):
    return (matrix @ v[..., None])[..., 0]


def log(matrix):
    return (
        Rotation.from_matrix(matrix.reshape(-1, 3, 3))
        .as_rotvec()
        .reshape(*matrix.shape[:-2], 3)
    )


def exp(v):
    return (
        Rotation.from_rotvec(v.reshape(-1, 3)).as_matrix().reshape(*v.shape[:-1], 3, 3)
    )


def skew(v):
    a, b, c = np.moveaxis(v, -1, 0)
    z = np.zeros_like(a)
    return np.stack((z, -c, b, c, z, -a, -b, a, z), -1).reshape(*v.shape[:-1], 3, 3)


def turn(source, target):
    cross = np.cross(source, target)
    sine = norm(cross)
    cosine = (source * target).sum(-1, keepdims=True)
    # Opposite vectors have infinitely many solutions. Pick a perpendicular.
    opposite = (sine[:, 0] < 1e-8) & (cosine[:, 0] < 0)
    if opposite.any():
        subset = source[opposite]
        cross[opposite] = np.cross(subset, np.eye(3)[np.abs(subset).argmin(1)])
    return unit(cross) * np.arctan2(sine, cosine)


def coupled_solve(blocks, rhs, coupling):
    """Solve a block tridiagonal system with diagonal inter-frame blocks."""
    n, size = rhs.shape
    bands = np.zeros((size + 1, n * size))
    for j in range(size):
        bands[j].reshape(n, size)[:, : size - j] = np.diagonal(
            blocks, offset=-j, axis1=1, axis2=2
        )
    bands[size, :-size] = -coupling.ravel()
    return solveh_banded(bands, rhs.ravel(), lower=True, check_finite=False).reshape(
        n, size
    )


def seed(anchors, bases, segments, center, axis, targets, directions, rest, neutral):
    """First line the grip up with the shaft. Roll it toward the shoulder."""

    def radial(v):
        return unit(v - directions * (v * directions).sum(1, keepdims=True))

    pose = bases.copy()
    aligned = exp(turn(bases[:, 3] @ axis, directions)) @ bases[:, 3]
    current = radial(aligned @ center)
    toward = radial(targets - anchors[:, 1])
    roll = np.arctan2(
        (np.cross(current, toward) * directions).sum(1), (current * toward).sum(1)
    )
    pose[:, 3] = exp(directions * roll[:, None]) @ aligned
    pose[:, 2] = pose[:, 3] @ rest.T
    elbow = targets - pose[:, 3] @ center - apply(pose[:, 2], segments[:, 2])
    pose[:, 1] = (
        exp(turn(unit(anchors[:, 2] - anchors[:, 1]), unit(elbow - anchors[:, 1])))
        @ bases[:, 1]
    )
    if neutral:
        # In a cross-body swing the grip passes the shoulder. The radial seed
        # can then flip by 180 degrees in one key. Bias it toward a straight wrist.
        straight = bases.copy()
        straight[:, 3] = bases[:, 2] @ rest
        pose = exp(log(straight @ transpose(pose)) * neutral) @ pose
    return pose


def limit(blocks, rhs, vector, index, threshold, gain):
    """Soft angular limit. Allow the contact constraint to take precedence."""
    distance = norm(vector)
    direction = unit(vector)
    excess = (distance - threshold).clip(min=0)
    weight = np.minimum(1, excess / 0.15) * gain
    rhs[:, index] += direction * excess * weight
    blocks[:, index, index] += (
        direction[:, :, None] * direction[:, None, :] * weight[:, :, None]
    )


def clearance(blocks, rhs, pose, extents, offsets, error, directions):
    """Sample the forearm for shaft collisions, including the flared wrist cuff."""
    for fraction in (0.2, 0.5, 0.9):
        back = extents[:, 3] + fraction * extents[:, 2]
        relative = -error - back
        radial = relative - directions * (directions * relative).sum(1, keepdims=True)
        penetration = (3.15 - norm(radial)).clip(min=0)
        jac = np.cross(offsets[:, :3] - back[:, None], unit(radial)[:, None])
        row = (jac[:, :, None, :] @ pose[:, :3]).reshape(len(pose), 9)
        weight = np.minimum(1, penetration / 0.25) * 4
        blocks[:, :9, :9] += row[:, :, None] * row[:, None, :] * weight[:, :, None]
        rhs[:, :9] += row * weight * penetration


def preserve_motion(blocks, rhs, pose, bases, coupling, weights):
    # Compare local rotations. Penalizing world-space changes would damp out
    # a real swing or turn of the torso in the captured animation.
    reference = bases.copy()
    reference[:, 1:] = pose[:, :-1] @ transpose(bases[:, :-1]) @ bases[:, 1:]
    correction = transpose(reference) @ pose
    delta = log(correction)
    rhs -= (delta * np.clip((np.pi - norm(delta)) / 0.6, 0, 1)).reshape(
        rhs.shape
    ) * weights

    # Smooth corrections only within continuous contact intervals.
    difference = log(transpose(correction[:-1]) @ correction[1:]).reshape(
        coupling.shape
    )
    rhs[:-1] += difference * coupling
    rhs[1:] -= difference * coupling
    diag = np.arange(rhs.shape[1])
    blocks[:-1, diag, diag] += coupling
    blocks[1:, diag, diag] += coupling


def regularize(blocks, rhs, pose, bases, extents, rest, along, coupling, weights):
    preserve_motion(blocks, rhs, pose, bases, coupling, weights)
    upper = unit(extents[:, 1])
    fore = unit(extents[:, 2])
    palm = unit(extents[:, 3])
    hand_inverse = transpose(pose[:, 3])
    wrist = slice(9, 12)
    limit(blocks, rhs, log(hand_inverse @ pose[:, 2] @ rest), wrist, 1.03, 66)
    limit(blocks, rhs, apply(hand_inverse, turn(palm, fore)), wrist, 1.04, 55)
    straight = apply(pose[:, 3] @ rest.T, along)
    limit(blocks, rhs, apply(hand_inverse, turn(straight, fore)), wrist, 1.04, 54)
    limit(
        blocks,
        rhs,
        apply(transpose(pose[:, 2]), turn(fore, upper)),
        slice(6, 9),
        2.28,
        125,
    )


def grip_system(
    pose, segments, anchors, targets, directions, axis, plane, *, axial=1.0
):
    """Linearize palm position and alignment about the current arm pose."""
    n = len(pose)
    extents = apply(pose, segments)
    offsets = np.cumsum(extents[:, ::-1], axis=1)[:, ::-1]
    error = targets - (anchors[:, 0] + offsets[:, 0])
    spin = turn(pose[:, 3] @ axis, directions)
    translation = -(skew(offsets) @ pose).transpose(0, 2, 1, 3).reshape(n, 3, 12)
    orientation = (plane[:, None] @ pose).transpose(0, 2, 1, 3).reshape(n, 3, 12)
    if axial != 1.0:
        # A closing palm can still slide along the shaft.
        projection = plane + axial * (np.eye(3) - plane)
        translation = projection @ translation
        error = apply(projection, error)
    jac = np.concatenate([translation, orientation * 3], axis=1)
    goal = np.column_stack([error, spin * 3])

    return extents, offsets, error, jac, goal


def advance(pose, blocks, rhs, coupling, step_limit, rate):
    delta = coupled_solve(blocks, rhs, coupling).reshape(len(pose), 4, 3)
    scale = np.maximum(1, norm(delta).max(1) / step_limit)
    update = np.cumsum(apply(pose, delta) * rate / scale[:, None], axis=1)
    return exp(update) @ pose


def fit(
    anchors,
    bases,
    center,
    axis,
    targets,
    directions,
    rest,
    frames,
    neutral=0,
    *,
    lock_only=False,
    upper_weight=1.0,
):
    """Damped least squares over shoulder, upper arm, forearm and wrist.

    The contact point has three translation constraints and two alignment
    constraints. Leave rotation around the shaft free to protect the wrist.
    Gradually increase contact stiffness, then project onto the shaft exactly.
    """
    n = len(anchors)
    segments = np.empty_like(anchors)
    segments[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
    segments[:, 3] = center
    pose = (
        bases.copy()
        if lock_only
        else seed(
            anchors, bases, segments, center, axis, targets, directions, rest, neutral
        )
    )
    weights = np.repeat([10.0, 1.4, 0.95, 1.0], 3)
    weights[:6] *= upper_weight
    plane = np.eye(3) - directions[:, :, None] * directions[:, None, :]
    continuity = (np.diff(frames) == 1)[:, None] * np.repeat([2, 1, 1, 0.75], 3)
    along = unit(segments[:, 2])

    for step in range(54 if lock_only else 0, 60):
        extents, offsets, error, jac, goal = grip_system(
            pose, segments, anchors, targets, directions, axis, plane
        )
        lock = step >= 54
        blocks = np.tile(np.diag(weights + (1.0 if lock else 1.5)), (n, 1, 1))
        rhs = np.zeros((n, 12))
        coupling = np.zeros_like(continuity)
        if not lock:
            coupling = continuity * (520 if step >= 4 else 195)
            regularize(
                blocks, rhs, pose, bases, extents, rest, along, coupling, weights
            )
            clearance(blocks, rhs, pose, extents, offsets, error, directions)
        strength = (
            0.4 if step < 12 else 12 if step < 25 else 280 if step < 49 else 20000
        )
        jt = transpose(jac) * strength
        blocks += jt @ jac
        rhs += apply(jt, goal)
        pose = advance(pose, blocks, rhs, coupling, 0.17, 0.95 if lock else 0.34)

    point = anchors[:, 0] + apply(pose, segments).sum(1)
    if (
        norm(targets - point).max() > 0.001
        or norm(pose[:, 3] @ axis - directions).max() > 0.0001
    ):
        raise ValueError("Could not solve wrist contact")
    return pose


def contact(actor, side, active, px):
    pole = active[:, actor.names["Pole"]]
    if (norm(pole[:, :3, 1]) < 1e-8).any():
        raise ValueError("Gripping a hidden pole")
    directions = unit(pole[:, :3, 1])
    origin = pole[:, :3, 3] * px
    marker = active[:, actor.names[side + "Grasp"], :3, 3] * px
    targets = origin + directions * ((marker - origin) * directions).sum(
        1, keepdims=True
    )
    return directions, marker, targets


def arm(actor, side, active, px):
    nodes = [
        actor.names[side + name] for name in ("Shoulder", "Arm", "ForeArm", "Hand")
    ]
    anchors = active[:, nodes][:, :, :3, 3] * px
    bases = active[:, nodes, :3, :3]
    bases = bases / np.linalg.norm(bases, axis=2, keepdims=True)
    bind = actor.transforms()
    rest = np.linalg.solve(bind[nodes[2], :3, :3], bind[nodes[3], :3, :3])
    return nodes, anchors, bases, rest


def corrections(nodes, bases, pose):
    for j, node in enumerate(nodes):
        base, moved = bases[:, j], pose[:, j]
        if j > 0:
            base = transpose(bases[:, j - 1]) @ base
            moved = transpose(pose[:, j - 1]) @ moved
        delta = log(transpose(base) @ moved)
        yield node, delta


def below_collar(pole, directions, targets, px):
    """Leave room above the index finger for the spear's thicker metal collar."""
    origin = pole[:, :3, 3] * px
    scale = norm(pole[:, :3, 1])
    station = ((targets - origin) * directions).sum(1, keepdims=True) / scale
    # The collar starts at 26.79 unscaled pixels. The farthest finger extends
    # 2.33 past the marker. Ease into the stop over a 0.7 pixel interval.
    overshoot = station - 24.25
    distance = np.where(
        overshoot < 0.35, (overshoot + 0.35).clip(min=0) ** 2 / 1.4, overshoot
    )
    return targets - directions * (distance * scale)


def align(
    actor,
    tracks,
    world,
    px,
    bank,
    side,
    rig,
    clip,
    amount,
    *,
    support=None,
    station=None,
):
    """Match the traced grip station. Keep the free hand's original motion."""
    loop = clip["extras"]["loop"]
    n = len(world) - 1
    if not (amount[:n] > 0.999).any():
        return {}
    # Repeated keys on both sides let the temporal solve see across the seam.
    pad = min(n, 15) if loop and n > 1 else 0
    order = np.arange(-pad, n + pad) % n
    frames = np.flatnonzero(amount[order] > 0.999)
    keys = order[frames]
    active = world[keys]

    directions, _, targets = contact(actor, side, active, px)
    if station is not None:
        origin = active[:, actor.names["Pole"], :3, 3] * px
        targets = origin + directions * station[keys, None]
    action = clip["name"]
    neutral = 0.4
    upper_weight = 1.0
    if support:
        slide, upper_weight = support
        targets += directions * slide
    # Here the elbow has to stay tucked as the guard covers his head.
    if bank == "Guard A" and side == "Right" and action == "GettingFreeFromWasp":
        neutral = 0.0
    if side == "Left":
        if action == "Hitting":
            neutral = 1.0
        if bank == "Guard B" and action == "DrinkingAle":
            # Make room for the open right hand passing under the left fist
            # as the guard reaches for his drink. Slide along the spear only.
            free = active[:, actor.names["RightGrasp"], :3, 3] * px
            targets += directions * (
                3 * np.clip((11 - norm(free - targets)) / 3.5, 0, 1)
            )

    if bank == "Guard B":
        targets = below_collar(active[:, actor.names["Pole"]], directions, targets, px)
    nodes, anchors, bases, rest = arm(actor, side, active, px)
    pose = fit(
        anchors,
        bases,
        rig.center,
        rig.axis,
        targets,
        directions,
        rest,
        frames,
        neutral,
        upper_weight=upper_weight,
    )

    # A flat grip near the far shoulder can still land in the wrong roll.
    # Retry that whole contact interval with a radial seed to avoid wrist flips.
    def bend(p):
        return norm(log(transpose(p[:, 3]) @ p[:, 2] @ rest)).max()

    if neutral and bend(pose) > np.radians(78):
        other = fit(
            anchors, bases, rig.center, rig.axis, targets, directions, rest, frames
        )
        if bend(other) < bend(pose):
            pose = other

    # Convert the solved world rotations to corrections in each joint's local frame.
    central = (frames >= pad) & (frames < n + pad)
    keys = keys[central]
    bases = bases[central]
    pose = pose[central]
    changes = {}
    for node, delta in corrections(nodes, bases, pose):
        # Interpolate through partial opening and closing while retaining the
        # exact pose at free keys. The final closure is handled on export.
        blend = np.column_stack([np.interp(np.arange(n + 1), keys, v) for v in delta.T])
        key = (actor.nodes[node].name, "rotation")
        changes[key] = (
            Rotation.from_quat(tracks[key])
            * Rotation.from_rotvec(blend * amount[:, None])
        ).as_quat()
    return changes

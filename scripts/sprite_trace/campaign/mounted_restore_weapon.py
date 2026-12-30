"""Fit the knight's two gloves and a freely pivoting flail to multiview measurements.

The action table stores ball, swivel and grip coordinates in native pixel units.
The ball was triangulated in 16 views using the small silver head as a cue.
The shaft and chain traces use bronze-colored pixels at the measured lengths.
The table includes hand corrections for occlusion, the undrawn part of the
rearing transition and the release of the grip when the rider falls.
"""

from itertools import pairwise

import numpy as np
from scipy.spatial.transform import Rotation

from guard_restore_ik import (
    apply,
    coupled_solve,
    exp,
    limit,
    log,
    norm,
    skew,
    transpose,
    turn,
    unit,
)
from mounted_restore_tack import CHAIN, SHAFT


def arm_nodes(a, side):
    return [a.names[side + name] for name in ("Shoulder", "Arm", "ForeArm", "Hand")]


def palm(side):
    return (
        np.array([-0.002, -0.064, 0.022])
        if side == "Left"
        else np.array([0.003, -0.064, 0.021])
    )


def grip_axis(side):
    # Both closed fists have their thumbs on the local forward side. At rest
    # the handle lies back along the left side of the saddle, in a reverse grip.
    return unit(
        np.array([0.21, 0.17, -0.96])
        if side == "Left"
        else np.array([0.24, -0.18, 0.954])
    )


def joint_jacobian(pose, origins, point, count=4):
    jac = -skew(point[:, None] - origins) @ pose
    jac[:, count:] = 0.0
    return jac.transpose(0, 2, 1, 3).reshape(len(pose), 3, 12)


def arm_system(pose, arm, segments, center, axis, swivel, radius):
    offsets = apply(pose[:, :3], segments)
    origins = arm[:, :1] + np.concatenate(
        (np.zeros_like(arm[:, :1]), np.cumsum(offsets, axis=1)), axis=1
    )
    grip = origins[:, 3] + pose[:, 3] @ center
    handle = pose[:, 3] @ axis
    pivot = grip + handle
    ball = pivot + swivel * radius
    return origins, grip, pivot, ball


def objective(blocks, rhs, jac, error, weight):
    trans = transpose(jac) * np.asarray(weight)[..., None, None]
    blocks += trans @ jac
    rhs += apply(trans, error)


def smooth(blocks, rhs, pose, bases, swivel, coupling, limits):
    local = pose.copy()
    local[:, 0] = transpose(bases[:, 0]) @ pose[:, 0]
    local[:, 1:] = transpose(pose[:, :-1]) @ pose[:, 1:]
    ref = np.broadcast_to(np.eye(3), local.shape).copy()
    ref[:, 1:3] = transpose(bases[:, :2]) @ bases[:, 1:3]
    turnback = log(transpose(local) @ ref)
    weights = np.repeat([12.0, 1.8, 1.8, 2.4], 3)
    near = np.arange(12)
    blocks[:, near, near] += weights
    rhs[:, :12] += turnback.reshape(len(pose), 12) * weights
    # Shoulder attachment to chest, then wrist to vambrace.
    limit(blocks, rhs, turnback[:, 0], slice(0, 3), 0.45, 220.0)
    limit(blocks, rhs, -log(local[:, 1]), slice(3, 6), 2.61, 125.0)
    limit(blocks, rhs, -log(local[:, 2]), slice(6, 9), 2.08, 160.0)
    limit(blocks, rhs, turnback[:, 3], slice(9, 12), 0.89, 220.0)
    # Smooth joint rotations only inside continuous same-hand intervals.
    differences = log(transpose(local[:-1]) @ local[1:]).reshape(len(local) - 1, 12)
    diff = np.column_stack([differences, turn(swivel[:-1], swivel[1:])])
    # Resolve redundant shoulder and forearm rolls in favor of a continuous
    # swing. Small movements have a tighter angular budget than a charge.
    angle = norm(diff.reshape(-1, 5, 3))[:, :, 0]
    penalty = (1.0 - limits / np.maximum(1e-8, angle)).clip(min=0.0)
    penalty *= np.array([105.0, 95.0, 95.0, 100.0, 12.0])
    coupling = coupling + np.repeat(penalty, 3, axis=1)
    rhs[:-1] += coupling * diff
    rhs[1:] -= coupling * diff
    diag = np.arange(15)
    blocks[:-1, diag, diag] += coupling
    blocks[1:, diag, diag] += coupling
    return coupling


def anatomy(blocks, rhs, pose, origins, grip, axis):
    upper = unit(origins[:, 2] - origins[:, 1])
    fore = unit(origins[:, 3] - origins[:, 2])
    hand = unit(grip - origins[:, 3])
    bend = turn(fore, upper)
    limit(blocks, rhs, apply(transpose(pose[:, 2]), bend), slice(6, 9), 2.29, 175.0)
    wrist = turn(hand, fore)
    limit(blocks, rhs, apply(transpose(pose[:, 3]), wrist), slice(9, 12), 1.01, 210.0)
    # Avoid driving the shaft through the bracer at a deep wrist bend.
    along = pose[:, 3] @ unit(axis)
    dot = (along * fore).sum(1, keepdims=True)
    desired = unit(along - 0.66 * dot * fore)
    limit(
        blocks,
        rhs,
        apply(transpose(pose[:, 3]), turn(along, desired)),
        slice(9, 12),
        0.43,
        80.0,
    )


def avoid(
    blocks, rhs, pose, origins, point, count, obstacles, radii, weight, lever=None
):
    delta = point[:, None] - obstacles
    gaps = norm(delta)[..., 0] - np.asarray(radii)
    index = gaps.argmin(1)
    closest = delta[np.arange(len(delta)), index]
    clearance = gaps.min(1)
    keep = clearance < 0.0
    if not keep.any():
        return
    direction = unit(closest)
    jac = joint_jacobian(pose, origins, point, count)
    if lever is not None:
        jac = np.concatenate((jac, -skew(lever)), axis=2)
    dim = jac.shape[2]
    row = (direction[:, None, :] @ jac)[:, 0]
    amount = np.clip(-clearance, 0, 3.0)
    w = weight * np.clip(amount / 0.4, 0.0, 1.0)
    blocks[:, :dim, :dim] += row[:, :, None] * row[:, None, :] * w[:, None, None]
    rhs[:, :dim] += row * (amount * w)[:, None]


def padding(a, m, px, opposite):
    """Spheres fitted to the cuirass, cuisses, rolled saddle and free glove."""

    def joint(name, offset=(0.0, 0.0, 0.0)):
        t = m[:, a.names[name]]
        return (t[:, :3, 3] + t[:, :3, :3] @ offset) * px

    points = [
        joint("Hips"),
        joint("Spine02"),
        joint("Spine01"),
        joint("Spine"),
        joint("Head", [0.0, 0.084, -0.014]),
        joint(opposite + "Hand", palm(opposite)),
        joint(opposite + "Hand"),
        joint(opposite + "ForeArm"),
        joint("Barrel", [0.0, -0.076, 0.27]),
        joint("Neck", [0.0, 0.125, 0.1]),
        joint("Neck", [-0.026, 0.155, 0.20]),
    ]
    radii = [4.9, 5.1, 5.05, 4.7, 3.8, 2.1, 2.3, 2.6, 9.1, 7.95, 6.45]
    arm = joint(opposite + "Arm")
    elbow = joint(opposite + "ForeArm")
    points.extend([arm, 0.5 * (arm + elbow), 0.5 * (elbow + joint(opposite + "Hand"))])
    radii.extend([3.35, 2.95, 2.4])
    for side in ("Left", "Right"):
        hip = joint(side + "UpLeg", [0.0, 0.0, -0.021])
        knee = joint(side + "Leg", [0.0, 0.0, -0.014])
        for frac, radius in [
            (0, 3.4),
            (0.28, 3.55),
            (0.56, 3.38),
            (0.81, 3.25),
            (1.0, 2.8),
        ]:
            points.append((1.0 - frac) * hip + frac * knee)
            radii.append(radius)
    return np.stack(points, axis=1), np.array(radii)


def seed_grips(pivot, rest, arm, proxies, radii, length):
    """Choose a reachable side of the saddle before the local joint solve.

    Near a knee or breastplate, both the inward and outward elbow can fit the
    projected handle. Inspect all directions around the swivel to avoid getting
    trapped on the inner side of a cuisse.
    """
    t = np.arange(392) + 0.5
    y = 2 * t / len(t) - 1.0
    theta = t * np.pi * (3.0 - np.sqrt(5.0))
    r = np.sqrt(1.0 - y * y)
    vectors = np.column_stack([r * np.cos(theta), y, r * np.sin(theta)])
    best = np.empty_like(rest)
    for start in range(0, len(best), 32):
        ix = slice(start, start + 32)
        trial = np.concatenate(
            [
                np.broadcast_to(vectors, (len(best[ix]), *vectors.shape)),
                unit(rest[ix] - pivot[ix])[:, None],
            ],
            axis=1,
        )
        options = pivot[ix, None] + length * trial
        distance = norm(options - arm[ix, 1, None])[..., 0]
        loss = 0.26 * (norm(options - rest[ix, None])[..., 0] ** 2)
        loss += 5.0 * (distance - 16.8).clip(min=0) ** 2
        loss += 1.2 * (8.0 - distance).clip(min=0) ** 2
        for extend, buffer in [
            (3.5, 1.42),
            (0.0, 2.52),
            (-4.3, 1.0),
            (-10.0, 1.0),
            (-16.0, 1.0),
        ]:
            q = options + trial * extend
            gaps = norm(q[:, :, None] - proxies[ix, None])[..., 0] - radii
            loss += 12.0 * (buffer - gaps.min(2)).clip(min=0) ** 2
        best[ix] = options[np.arange(len(best[ix])), loss.argmin(1)]
    return best


def project(pose, bases):
    """Enforce joint ROM even on frames with unreachable source measurements."""
    for i, angle in enumerate([0.56, 2.66, 2.12, 0.99]):
        parent = bases[:, 0] if not i else pose[:, i - 1]
        delta = log(transpose(parent) @ pose[:, i])
        pose[:, i] = parent @ exp(
            delta * np.minimum(1.0, angle / np.maximum(norm(delta), 1.0e-8))
        )


def resolve(blocks, rhs, pose, bases, continuity, tight):
    delta = coupled_solve(blocks, rhs, continuity).reshape(len(pose), 5, 3)
    if not tight:
        return delta
    local = pose.copy()
    local[:, 0] = transpose(bases[:, 0]) @ pose[:, 0]
    local[:, 1:] = transpose(pose[:, :-1]) @ pose[:, 1:]
    direction = log(local @ exp(delta[:, :4]))
    outward = unit(direction)
    excursion = norm(direction) - np.array([0.56, 2.66, 2.12, 0.99])[None, :, None]
    # At a limit, solve the remaining degrees of freedom rather than rotating
    # one parent's pose after the fact and moving the whole chain off target.
    for i in range(4):
        axis = outward[:, i]
        weight = (excursion[:, i] > 0.0) * 7500.0
        cap = (axis * delta[:, i]).sum(1, keepdims=True) - excursion[:, i]
        index = slice(i * 3, i * 3 + 3)
        blocks[:, index, index] += axis[:, :, None] * axis[:, None, :] * weight[:, None]
        rhs[:, index] += axis * weight * cap
    return coupled_solve(blocks, rhs, continuity).reshape(len(pose), 5, 3)


def consensus(pose, swivel, bases, goals, grip, pivot, ball):
    """Reuse good solutions for the repeated hold at different action boundaries."""
    loss = (
        norm(goals[:, 0] - ball)[:, 0]
        + 0.29 * norm(goals[:, 1] - pivot)[:, 0]
        + 0.09 * norm(goals[:, 2] - grip)[:, 0]
    )
    _, groups = np.unique(goals.reshape(len(pose), -1), axis=0, return_inverse=True)
    order = np.argsort(loss)
    _, rank = np.unique(groups[order], return_index=True)
    best = order[rank][groups]
    use = loss > loss[best] + 1.25
    pose[use] = pose[best[use]]
    swivel[use] = swivel[best[use]]
    project(pose, bases)


def fit(arm, bases, side, goals, px, links, torso, proxies, radii):
    n = len(arm)
    target, pin, rest = goals.transpose(1, 0, 2)
    segments = apply(transpose(bases[:, :3]), np.diff(arm, axis=1))
    center = palm(side) * px
    axis = grip_axis(side) * px * SHAFT
    radius = CHAIN * px
    seed = seed_grips(pin, rest, arm, proxies, radii, norm(axis))
    rest = 0.85 * seed + 0.15 * rest
    pose = bases.copy()
    # Bend the elbow outward while respecting the two segment lengths.
    ray = unit(rest - arm[:, 1])
    pole = unit(arm[:, 2] - arm[:, 1]) + np.array(
        [0.56 if side == "Left" else -0.56, -0.44, -0.15]
    )
    lateral = unit(pole - ray * (pole * ray).sum(1, keepdims=True))
    reach = norm(rest - arm[:, 1]).clip(min=3.0)
    upper = norm(segments[:, 1])
    lower = norm(segments[:, 2] + center)
    advance = np.clip((reach**2 + upper**2 - lower**2) / (2.0 * reach), -upper, upper)
    elbow = (
        arm[:, 1]
        + advance * ray
        + np.sqrt((upper**2 - advance**2).clip(min=0)) * lateral
    )
    pose[:, 1] = (
        exp(turn(unit(arm[:, 2] - arm[:, 1]), unit(elbow - arm[:, 1]))) @ bases[:, 1]
    )
    fore = apply(bases[:, 2], segments[:, 2] + center)
    pose[:, 2] = exp(turn(unit(fore), unit(rest - elbow))) @ pose[:, 2]
    pose[:, 3] = exp(turn(pose[:, 2] @ unit(axis), unit(pin - rest))) @ pose[:, 2]
    swivel = unit(target - pin)
    difference = norm(np.diff(target, axis=0))[:, 0]
    gain = np.maximum(0.22, 1.0 / (1.0 + difference**2 / 95.0))
    coupling = (links * gain)[:, None] * np.repeat([16.0, 10.0, 10.0, 8.0, 8.0], 3)
    limits = np.array([0.18, 0.38, 0.35, 0.30, 0.62]) + np.clip(
        difference / 27.0, 0.0, 1.0
    )[:, None] * [0.26, 0.78, 0.70, 0.58, 1.15]
    limits[~links] = 4.0
    for it in range(78):
        origins, grip, pivot, ball = arm_system(
            pose, arm, segments, center, axis, swivel, radius
        )
        if it == 41:
            consensus(pose, swivel, bases, goals, grip, pivot, ball)
            continue
        damping = 5.0 if it < 20 else 2.0
        blocks = np.broadcast_to(np.eye(15) * damping, (n, 15, 15)).copy()
        rhs = np.zeros((n, 15))
        jac = np.zeros((n, 3, 15))
        jac[:, :, :12] = joint_jacobian(pose, origins, grip)
        objective(blocks, rhs, jac, rest - grip, 0.42 if it < 18 else 0.21)
        jac[:, :, :12] = joint_jacobian(pose, origins, pivot)
        objective(blocks, rhs, jac, pin - pivot, 0.68)
        jac[:, :, 12:] = -skew(swivel * radius)
        objective(blocks, rhs, jac, target - ball, 1.8 if it < 44 else 4.0)
        continuity = smooth(blocks, rhs, pose, bases, swivel, coupling, limits)
        anatomy(blocks, rhs, pose, origins, grip, axis)
        if it > 8:
            avoid(
                blocks,
                rhs,
                pose,
                origins,
                origins[:, 2],
                2,
                torso,
                [6.7, 7.5, 6.8],
                7.0,
            )
            avoid(
                blocks,
                rhs,
                pose,
                origins,
                origins[:, 3],
                3,
                torso,
                [6.1, 6.5, 6.4],
                6.0,
            )
            avoid(blocks, rhs, pose, origins, grip, 4, torso, [6.2, 6.6, 6.5], 6.0)
            avoid(blocks, rhs, pose, origins, grip, 4, proxies, radii + 2.42, 14.0)
            avoid(
                blocks, rhs, pose, origins, origins[:, 3], 3, proxies, radii + 2.05, 8.0
            )
            for length in (-3.48, -2.1, 3.2, 6.0, 10.0, 14.0, 17.3):
                sample = grip + length * unit(pivot - grip)
                avoid(
                    blocks, rhs, pose, origins, sample, 4, proxies, radii + 1.32, 15.0
                )
            avoid(
                blocks,
                rhs,
                pose,
                origins,
                ball,
                4,
                proxies,
                radii + 3.26,
                14.0,
                swivel * radius,
            )
        delta = resolve(blocks, rhs, pose, bases, continuity, it >= 31)
        scale = np.minimum(1.0, 0.28 / np.maximum(norm(delta).max(1), 1e-8))
        delta *= 0.83 * scale[:, None]
        pose = exp(np.cumsum(apply(pose, delta[:, :4]), axis=1)) @ pose
        if it >= 31:
            project(pose, bases)
        swivel = apply(exp(delta[:, 4]), swivel)
    origins, grip, pivot, ball = arm_system(
        pose, arm, segments, center, axis, swivel, radius
    )
    return pose, origins, grip, pivot, ball


def quat(frames):
    return Rotation.from_matrix(frames).as_quat()


def orient(z):
    forward = np.broadcast_to([0.0, 0.0, 1.0], z.shape)
    return exp(turn(forward, unit(z)))


def chain_frames(rows, direction):
    """Parallel transport the links to avoid spinning around the chain axis."""
    frames = orient(direction)
    steps = exp(turn(direction[:-1], direction[1:]))
    starts = np.flatnonzero([k == 0 for _, k in rows])
    for i, j in zip(starts, [*starts[1:], len(rows)], strict=True):
        if j <= i + 1:
            continue
        for index in range(i + 1, j):
            frames[index] = steps[index - 1] @ frames[index - 1]
        # Share the residual roll across the cycle instead of snapping on wrap.
        close = exp(turn(direction[j - 1 : j], direction[i : i + 1]))[0]
        roll = log((close @ frames[j - 1]).T @ frames[i])
        phase = np.arange(j - i) / (j - i)
        frames[i:j] = frames[i:j] @ exp(phase[:, None] * roll)
    return frames


def solve(a, w, rows, px, targets):
    """Fit the active arm, preserving the alternate arm and the rein pose."""
    sides, goals = targets.sides, targets.flail
    n = len(rows)
    changes = {}
    world = w.copy()
    grip = goals[:, 2].copy()
    shaft = orient(goals[:, 1] - grip)
    chain = unit(goals[:, 0] - goals[:, 1])
    for side, opposite in (("Left", "Right"), ("Right", "Left")):
        joints = arm_nodes(a, side)
        used = np.flatnonzero(sides == side)
        subset = w[used]
        mats = subset[:, joints]
        arm = mats[:, :, :3, 3] * px
        bases = mats[:, :, :3, :3]
        links = np.array(
            [b == r + 1 and rows[r][0] == rows[b][0] for r, b in pairwise(used)]
        )
        torso = (
            subset[:, [a.names[k] for k in ("Spine01", "Spine", "neck")]][:, :, :3, 3]
            * px
        )
        proxies, radii = padding(a, subset, px, opposite)
        pose, origins, g, p, b = fit(
            arm, bases, side, goals[used], px, links, torso, proxies, radii
        )
        grip[used] = g
        shaft[used] = pose[:, 3] @ orient(grip_axis(side)[None])[0]
        chain[used] = unit(b - p)
        for k, node in enumerate(joints):
            world[used, node, :3, :3] = pose[:, k]
            world[used, node, :3, 3] = origins[:, k] / px
            parent = joints[k - 1] if k else a.names["Spine"]
            changes[a.nodes[node].name, "rotation"] = quat(
                transpose(world[:, parent, :3, :3]) @ world[:, node, :3, :3]
            )
    right = world[:, a.names["RightHand"]]
    inv = transpose(right[:, :3, :3])
    changes["Handle", "rotation"] = quat(inv @ shaft)
    changes["Handle", "translation"] = apply(inv, grip / px - right[:, :3, 3])
    changes["Chain", "rotation"] = quat(
        chain_frames(rows, apply(transpose(shaft), chain))
    )
    changes["Chain", "translation"] = np.broadcast_to([0.0, 0.0, SHAFT], (n, 3))
    return world, changes

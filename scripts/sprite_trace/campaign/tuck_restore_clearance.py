"""Correct local contacts with Tuck's robe while preserving his grip."""

import numpy as np
from scipy.spatial.transform import Rotation

from soldier_restore_arms import norm, unit
from tuck_restore_hand import SIDES, patch, surface
from tuck_restore_posture import px


def masks(a):
    graph = surface(a, px(a))
    hands = [patch(graph, side)[-1] < 0.42 for side in SIDES]
    sleeve = []
    for side in SIDES:
        ids = [
            i
            for i, node in enumerate(a.ids)
            if a.nodes[node].name.startswith(side + "Curl")
            or a.nodes[node].name in (side + "Arm", side + "ForeArm", side + "Hand")
        ]
        sleeve.append((a.w * np.isin(a.j, ids)).sum(1) > 0.29)
    return hands, ~(sleeve[0] | sleeve[1])


def planes(count=322):
    i = np.arange(count)
    y = (i + 0.5) * 2 / count - 1
    a = 2.39996323 * i
    s = np.sqrt(1 - y * y)
    return np.concatenate(
        [np.stack([s * np.sin(a), y, s * np.cos(a)], 1), np.eye(3), -np.eye(3)]
    )


def correction(v, hand, body, pivot, angles):
    """Find a small rotation that separates the hand from adjacent robe panels."""
    h = v[hand]
    center = h.mean(0)
    near = body & (norm(v - center) < 5.5)
    if not near.any():
        return np.zeros(3), 0
    bound = (v[near] @ angles.T).max(0)
    estimate = h @ angles.T
    g = estimate.min(0) - bound
    if g.max() > 0.17:
        return np.zeros(3), g.max()
    flat = h[estimate.argmin(0)] - pivot
    cross = np.cross(flat, angles)
    gain = norm(cross)
    # Rank separating planes by the angular displacement needed at the shoulder.
    idx = np.argsort((0.19 - g) / (gain + 0.05))[:8]
    dirs = angles[idx]
    theta = np.zeros((len(idx), 3))
    for _ in range(5):
        q = (h - pivot) @ np.swapaxes(Rotation.from_rotvec(theta).as_matrix(), 1, 2)
        proj = ((q + pivot) * dirs[:, None]).sum(2)
        gap = proj.min(1) - bound[idx]
        axis = np.cross(q[np.arange(len(idx)), proj.argmin(1)], dirs)
        delta = axis * ((0.19 - gap) / np.maximum(1, norm(axis) ** 2))[:, None]
        theta += delta
    score = norm(theta) + np.abs(gap - 0.19)
    j = score.argmin()
    return theta[j], g.max()


def swing(a, world, side, angles):
    turn = Rotation.from_rotvec(angles).as_matrix()
    for bone in ("Arm", "ForeArm", "Hand"):
        j = a.names[side + bone]
        world[j, :3, :3] = turn @ world[j, :3, :3]


def release(a, m, spans):
    """Clear the fingertips on neutral and crouching gestures."""
    hands, bodymask = masks(a)
    p = px(a)
    candidates = planes()
    active = np.zeros(len(m), bool)
    right = ("WaitingUpright", "Weeping", "Pointing", "UnlockingDoor")
    left = (
        "WaitingCrouched",
        "TransitionWalkingCrouchedWalkingUpright",
        "TransitionClimbingLadderUpWaitingCrouched",
        "TransitionWaitingCrouchedClimbingLadderDown",
        "ExtractingArrowCrouched",
        "ParryingLeftSmalltalk",
        "StandingUpSword",
        "UnlockingDoor",
        "TransitionWaitingHiddenWaitingUpright",
        "TakingCrouched",
    )
    for side, hand, group in zip(SIDES, hands, (right, left), strict=True):
        joint = a.names[side + "Arm"]
        for act in group:
            sl = spans[act]
            for k in range(sl.start, sl.stop):
                v = a.skin(m[k]) * p
                axis, gap = correction(
                    v, hand, bodymask, m[k, joint, :3, 3] * p, candidates
                )
                if gap >= 0.14 or norm(axis) > 0.21 or norm(axis) < 0.001:
                    continue
                swing(a, m[k], side, axis)
                active[k] = True
    return active


def swivel(world, chain, elbow_arc, twist):
    """Orbit the elbow about the shoulder-to-wrist line, then turn the cuff."""
    upper, fore, _ = chain
    arm, elbow, hand = world[list(chain), :3, 3]
    q = Rotation.from_rotvec(unit(hand - arm) * np.radians(elbow_arc)).as_matrix()
    t = Rotation.from_rotvec(unit(hand - elbow) * np.radians(twist)).as_matrix()
    world[upper, :3, :3] = q @ world[upper, :3, :3]
    world[fore, :3, :3] = q @ t @ world[fore, :3, :3]
    world[fore, :3, 3] = arm + q @ (elbow - arm)


def clear(a, m, spans):
    active = release(a, m, spans)
    # The fall folds the robe back over itself. Use the first separating
    # rotations from surface tests, as a convex envelope fills the fold.
    for name, key, side, angles in (
        ("DyingCrouched", 1, "Left", [0.84, 0.33, 0.59]),
        ("DyingSword", 2, "Left", [1.60, 0, 1.38]),
        ("FallingBackSword", 6, "Right", [-1.88, -0.83, 0.025]),
    ):
        k = spans[name].start + key
        swing(a, m[k], side, np.radians(angles))
        active[k] = True
    # Smallest contact-free elbow and sleeve angles from the sampled grid.
    chain = [a.names["Right" + name] for name in ("Arm", "ForeArm", "Hand")]
    for name, key, arc, twist in (
        ("ParryingLowRightSmalltalk", 3, 4, 0),
        ("StandingUpSword", 1, 4, 4),
        ("StandingUpSword", 2, -16, -44),
        ("StandingUpSword", 5, 4, 0),
    ):
        k = spans[name].start + key
        swivel(m[k], chain, arc, twist)
        active[k] = True
    return active

"""Carry a rigid crossbow through the bank's close-combat swings."""

import numpy as np
from armfit import align, unit
from scipy.spatial.transform import Rotation
from stock_hands import SIDES

# These attacks use the crossbow as a two-handed club. A few have the
# same views under different names, with their own clocks and hit events.
FIGHT = (
    "StrikingRightSmalltalk",
    "StrikingLeftSmalltalk",
    "StrikingLowRightSmalltalk",
    "StrikingLowLeftSmalltalk",
    "ParryingRightSmalltalk",
    "ParryingLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowLeftSmalltalk",
    "StrikingStraightSword",
    "StrikingStraightStrongSword",
    "StrikingRightSword",
    "StrikingLeftSword",
    "StrikingRoundRightSword",
    "StrikingRoundLeftSword",
    "TransitionWaitingSwordParryingSword",
    "ParryingLowSword",
    "ExecutingSword",
    "BeingWeakSword",
    "BeingHitSword",
    "BeingStunnedSword",
)
MATCHED = (
    "StrikingDownSword",
    "StrikingSemiroundRightSword",
    "StrikingSemiroundLeftSword",
    "Menacing",
    "TransitionWaitingSwordMenacing",
    "TransitionMenacingWaitingSword",
    "TransitionParryingSwordWaitingSword",
    "ParryingSword",
)
# Sliding towards the butt puts the forward hand under the balance point
# when the bow goes overhead or turns edge-on for a block.
REAR = (
    "StrikingRightSmalltalk",
    "StrikingLeftSmalltalk",
    "StrikingLowLeftSmalltalk",
    "ExecutingSword",
)
BLOCK = ("TransitionWaitingSwordParryingSword", "ParryingLowSword", "BeingHitSword")
LIFT = ("StrikingRightSmalltalk", "ExecutingSword", "BeingHitSword")
SPIN = ("StrikingRoundLeftSword", "StrikingSemiroundLeftSword")
SWEEP = (
    "StrikingRightSmalltalk",
    "StrikingRoundRightSword",
    "StrikingSemiroundRightSword",
    "ExecutingSword",
)
FAST = ("TransitionMenacingWaitingSword", "BeingStunnedSword", "BeingHitSword")
WIDE = (
    *REAR,
    *BLOCK,
    *SPIN,
    "TransitionMenacingWaitingSword",
    "BeingStunnedSword",
    "TransitionParryingSwordWaitingSword",
    "StrikingRightSword",
    "StrikingLeftSword",
    "StrikingRoundRightSword",
    "StrikingSemiroundRightSword",
)


def join_poses(table):
    """Reuse only corresponding poses, retaining each clip's own metadata."""
    result = {}
    if "WaitingAlerted" not in table:
        return result
    stance = table["WaitingAlerted"][0]
    for name in FIGHT:
        if name not in table:
            continue
        p = table[name].copy()
        if name.endswith("Smalltalk") or name.startswith(
            ("StrikingStraight", "BeingHit", "BeingStunned", "Executing")
        ):
            p[0] = stance
        if name in ("StrikingStraightSword", "ParryingLowSword"):
            p[-1] = stance
        result[name] = p
    for side in ("Right", "Left"):
        full = f"StrikingRound{side}Sword"
        if full in result:
            result[f"StrikingSemiround{side}Sword"] = result[full]
    if "StrikingLowRightSmalltalk" in result:
        threat = result["StrikingLowRightSmalltalk"]
        result["StrikingDownSword"] = threat
        result["Menacing"] = threat[3:4]
        if "WalkingSword" in table:
            start = table["WalkingSword"][0]
            result["TransitionWaitingSwordMenacing"] = np.stack(
                [start, threat[2], threat[3]]
            )
            result["TransitionMenacingWaitingSword"] = np.stack(
                [threat[3], threat[5], start]
            )
    if "TransitionWaitingSwordParryingSword" in result:
        block = result["TransitionWaitingSwordParryingSword"]
        result["TransitionParryingSwordWaitingSword"] = block[::-1]
        result["ParryingSword"] = block[-1:]
        if "ParryingLowSword" in result:
            result["ParryingLowSword"][0] = block[-1]
    return result


def swing(a, name, w, origin, basis, k, i, end, f, px):
    """Take an arc around the chest and keep both wrists within reach."""
    spine = "Spine01" if name in LIFT else "Spine"
    centre = w[:, a.names[spine], :3, 3]
    start = origin[i] - centre[i]
    finish = origin[end] - centre[end]
    radius = (1 - f) * np.linalg.norm(start) + f * np.linalg.norm(finish)
    if name in (
        "TransitionWaitingSwordParryingSword",
        "TransitionParryingSwordWaitingSword",
    ):
        radius += 4 * f * (1 - f) * 1.2 / px
    elif name in SPIN and i == 0:
        # Clear the breastplate as the butt passes over the right shoulder.
        radius += 4 * f * (1 - f) * 0.6 / px
    origin[k] = centre[k] + unit((1 - f) * start + f * finish) * radius

    # A sweeping tip can make the farther hand overextend between keys.
    # Shift the entire grip into the overlap of the two reach spheres.
    limits = []
    for arm, _ in SIDES:
        ids = [a.names[arm + part] for part in ("Arm", "ForeArm", "Hand")]
        shoulder, elbow, wrist = w[k, ids, :3, 3]
        reach = (
            np.linalg.norm(elbow - shoulder) + np.linalg.norm(wrist - elbow) - 0.03 / px
        )
        left = basis[i].T @ (w[i, ids[2], :3, 3] - origin[i])
        right = basis[end].T @ (w[end, ids[2], :3, 3] - origin[end])
        grip = basis[k] @ ((1 - f) * left + f * right)
        limits.append((shoulder - grip, reach))
    for _ in range(10):
        inside = True
        for centre, reach in limits:
            step = origin[k] - centre
            excess = np.linalg.norm(step) - reach
            if excess > 1e-8:
                origin[k] -= unit(step) * excess
                inside = False
        if inside:
            break


def elbow_offset(a, name, side, w, carry, basis, k, i, end, f, px):
    """Lead with the rear elbow when the raised butt passes the cuff."""
    if name in ("StrikingLeftSmalltalk", "StrikingLowLeftSmalltalk"):
        return 0
    elbow = w[:, a.names[side + "ForeArm"], :3, 3]
    if side == "Left" and name in SWEEP:
        # Near full extension the interpolated elbow can cross the wrist
        # axis, flipping the arm between adjacent keys. Transport its bend
        # plane along that axis and interpolate the angle of the plane.
        shoulder = w[:, a.names[side + "Arm"], :3, 3]
        wrist = w[:, a.names[side + "Hand"], :3, 3]
        start = unit(wrist[i] - shoulder[i])
        finish = unit(wrist[end] - shoulder[end])
        axis = unit(carry(wrist) - shoulder[k])
        n = unit(np.cross(start, elbow[i] - shoulder[i]))
        m = unit(np.cross(finish, elbow[end] - shoulder[end]))
        m = align(finish, start) @ m
        angle = np.arctan2(np.cross(n, m) @ start, n @ m)
        turn = Rotation.from_rotvec(start * (f * angle))
        pole = align(start, axis) @ turn.apply(np.cross(n, start))
        return pole / px - (elbow[k] - shoulder[k])
    offset = carry(elbow) - elbow[k]
    if side == "Right" and i == 0 and (name in LIFT or "Right" in name):
        up = 6.0 if name in ("ExecutingSword", "BeingHitSword") else 1.8
        offset += (basis[k] @ [-5.0, up, 0.0]) * (4 * f * (1 - f) / px)
    return offset

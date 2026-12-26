"""Measure Scatlock's two-handed axe at idle, on the ladder and in combat."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import unit
from refine_guards import hull, refine
from repair_mounted import _axe, _dimensions, _hand, _put

REST = (-17, 38, 16, -0.84, 0.5, 0.18, 0.5, 0.86, 0)
READY = (-19, 46, 1, -0.47, 0.84, -0.26, 0.65, 0.5, 0.57)
# Blade center and shaft/edge unit vectors triangulated from opposed facings.
BORED = [
    (0, 5, 14, 0, -1, -0.13, 0, 0, 1),
    (-3, 6, 14, -0.27, -0.96, -0.08, 0, 0, 1),
    (-7, 7, 15, -0.58, -0.81, 0, 0.4, -0.4, 0.8),
    (-12, 15, 16, -0.78, -0.62, 0.02, 0.4, -0.7, 0.3),
    (-16, 25, 15, -0.93, -0.33, 0.12, 0.3, -0.93, 0.35),
    (-17, 32, 15, -1, -0.05, 0.14, 0.1, -0.98, 0.2),
    REST,
]
EXECUTE = [
    READY,
    (1, 49, 11, -0.52, 0.85, 0.1, 0.76, 0.45, 0.4),
    (11, 53, 9, -0.08, 0.96, 0.29, 0.8, -0.25, 0.4),
    (12, 60, 8, 0.54, 0.73, 0.41, 0.76, -0.55, 0.18),
    (16, 54, -6, 0.68, -0.08, 0.73, 0.36, 0.91, -0.22),
    (14, 52, -12, 0.94, -0.21, 0.26, 0.23, 0.96, 0.03),
    (9, 52, -19, 0.47, -0.15, -0.88, 0.42, 0.9, 0.13),
    (-3, 50, -20, -0.26, 0.18, -0.95, 0.61, -0.77, -0.19),
    (-2, 56, 18, -0.08, 0.82, -0.56, 0.1, 0.55, 0.83),
    (0, 7, 40, 0.03, -0.05, 1, 0, 1, 0.05),
    (0, 7, 40, 0.03, -0.05, 1, 0, 1, 0.05),
    (-21, 23, 27, -0.7, 0.36, 0.62, 0.61, 0.75, 0.26),
    READY,
]
LADDER = [
    (2, 52, 14, 1, 0.12, -0.2),
    (2, 46, 18, 1, 0.13, -0.19),
    (2, 43, 19, 1, 0.06, -0.12),
    (1, 41, 20, 0.75, 0.49, -0.41),
    (2, 40, 19, 0.83, 0.5, -0.28),
    (2, 40, 18, 0.83, 0.5, -0.29),
    (2, 40, 18, 0.83, 0.5, -0.29),
    (1, 42, 18, 0.89, 0.34, -0.16),
    (0, 43, 20, 1, -0.08, 0.18),
    (1, 46, 18, 0.92, 0.3, -0.15),
    (2, 50, 16, 1, 0.02, -0.17),
    (2, 52, 15, 1, 0.04, -0.23),
]

GUARD = {
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
    "WaitingSword",
    "StrikingStraightSword",
}
EXTRA = GUARD | {
    "WaitingUpright",
    "WalkingUpright",
    "Rolling",
    "WriggleUnderNet",
    "TransitionMenacingWaitingSword",
    "TransitionWaitingSwordMenacing",
    "Menacing",
}


def select(bank, actions):
    enabled = {
        a
        for a in actions
        if a in EXTRA
        or a.startswith(("Striking", "Parrying", "Executing", "ClimbingLadder"))
        or "Menacing" in a
        or "Bored" in a
        or a
        in (
            "WaitingSword",
            "WaitingUpright",
            "Provoking",
            "TransitionRaisingSword",
            "TransitionLoweringSword",
            "TransitionWaitingSwordParryingSword",
            "TransitionParryingSwordWaitingSword",
        )
    }
    return enabled if bank == "Scatlock" else set(), repair, ()


def trace(action, k):
    if "Bored" in action:
        i = (
            0
            if action == "WaitingUprightBored"
            else 6
            if action == "WaitingUprightBoredRandom"
            else 6 - k
            if action.endswith("Bored")
            else k
        )
        return BORED[i], (32, 35) if not i else (23, 32) if i == 1 else (14, 30)
    if action.startswith("ClimbingLadder"):
        row = LADDER[11 - k if "Down" in action else k]
        return (*row, 0, 1, 0), (9, None)
    if action == "ExecutingSword":
        return EXECUTE[k], (20, 28) if k in (9, 10) else (11, 27)
    if action in ("WaitingUpright", "WalkingUpright"):
        return REST, (12, 28)
    if action == "Rolling":
        return [
            (5, 16, 8, 0.6, 0.43, -0.65, 0, 1, 0.6),
            (0, 14, -15, 0.48, -0.73, -0.55, 0, 0.4, -1),
            (1, 6, 3, 0.44, -0.45, 0.82, 0.1, 1, 0.3),
            (-7, 3, 11, 0.33, -0.18, 0.92, 0.6, 0.65, 0.1),
        ][k], (10, 22)
    if action == "WriggleUnderNet":
        return (12, 17, -18, -0.12, 0.08, -1, 1, 0.1, 0), (None, 13)
    if "Menacing" in action:
        i = 2 if action == "Menacing" else 2 - k if action.endswith("Sword") else k
        return [
            READY,
            (-14, 50, 35, -0.12, 0.52, 0.85, 0.77, 0.33, -0.16),
            (-1, 15, 51, -0.1, -0.38, 0.92, 0.97, 0.15, 0.1),
        ][i], (18, 30) if i else (12, 27)
    if action in GUARD:
        return READY, (12, 27)
    if action == "StrikingDownSword" and k in (5, 6):
        return (-2, 16, 52, 0, -0.35, 1, 0, 0.95, 0.35), (19, 30)
    trial = _axe("Scatlock", action, k)
    return (np.concatenate(trial) if trial else None), (12, 27)


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    action = clip.name
    last = None
    for k in range(len(clip.extras["frames"])):
        target = hull(bank, action, k)
        row, holds = trace(action, k)
        if row is None:
            if target:
                refine(actor, tracks, k, px, target, False, False, preserve_hands=True)
            continue
        tip, axis, edge = np.array(row, dtype=float).reshape(3, 3)
        axis = unit(axis)
        edge = unit(edge - (edge @ axis) * axis)
        if last is not None and edge @ last < 0:
            edge = -edge
        last = edge
        matrix = np.stack([edge, axis, np.cross(edge, axis)], 1)
        _put(tracks, k, "Axe", (tip - 21 * axis) / px, matrix)
        m = actor.transforms({key: v[k] for key, v in tracks.items()})
        for side, offset in zip(("Right", "Left"), holds):
            if not offset and side == "Right":
                continue
            goal = (
                (tip - offset * axis)
                if offset
                else np.array([9, 42 if k < 3 or k > 8 else 53, 12])
            )
            _hand(actor, bind, m, h, tracks, k, side, goal / px)
        if target:
            temp = dict(tracks)
            for path in ("translation", "rotation"):
                temp["Pole", path] = tracks["Axe", path]
            refine(
                actor, temp, k, px, target, False, False, preserve_hands=None in holds
            )
        _seat(actor, tracks, k, px, holds)


def _seat(actor, tracks, k, px, holds):
    """Keep the haft against reachable palms when the measured grip is too far."""
    matrix = actor.transforms({key: v[k] for key, v in tracks.items()})
    palms = []
    for side, offset in zip(("Right", "Left"), holds):
        if offset is not None:
            hand = matrix[actor.names[side + "Hand"], :3, 3]
            elbow = matrix[actor.names[side + "ForeArm"], :3, 3]
            palms.append(hand * px + 1.95 * unit(hand - elbow))
    center = tracks["Axe", "translation"][k] * px
    rot = Rotation.from_quat(tracks["Axe", "rotation"][k]).as_matrix()
    edge, axis = rot[:, 0], rot[:, 1]
    if len(palms) == 2:
        delta = palms[0] - palms[1]
        if abs(delta @ axis) > 3 and np.linalg.norm(np.cross(delta, axis)) > 1:
            axis = unit(delta) * np.sign(delta @ axis)
            edge = unit(edge - (edge @ axis) * axis)
    distances = (np.array(palms) - center) @ axis
    midpoint = np.clip(
        distances.mean(),
        distances.mean() - distances.min() - 9,
        17 - distances.max() + distances.mean(),
    )
    _put(
        tracks,
        k,
        "Axe",
        (np.mean(palms, axis=0) - midpoint * axis) / px,
        np.stack([edge, axis, np.cross(edge, axis)], 1),
    )

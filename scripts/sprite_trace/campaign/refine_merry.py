"""Resolve ambiguous attack poses using hand-traced guard, swing and recoil keys."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import arm_pose
from batches import height
from contact_fit import fit
from repair_merry import WEAPONS, palm, unit

# World-space grip xyz in native pixels, direction from grip towards the
# weapon tip, and trunk pitch in degrees. Annotated from D00/04/08/12.
# Frames with a stationary weapon retain their original hold durations.
_GUARD = {
    "Trainer": (-9, 26, 14, 2, 7, 6, 0),
    "MerryManA": (-10, 30, 15, 4, 9, 4, 0),
    "MerryManB": (0, 30, 8, 1, -2, 10, 0),
    "MerryManC": (-5, 37, 16, 0, 10, 1, 0),
}
_EXECUTE = {
    "Trainer": [
        _GUARD["Trainer"],
        (-8, 43, 11, 5, 8, -4, -10),
        (0, 55, -10, 1, -3, -9, -32),
        (-1, 43, 19, 7, 7, 1, -4),
        (-13, 19, 21, -1, -6, 9, 48),
        (-13, 19, 21, -1, -6, 9, 48),
        (-13, 20, 16, -4, -6, 7, 40),
    ],
    "MerryManA": [
        _GUARD["MerryManA"],
        (-16, 41, 9, 8, 6, -3, -6),
        (-15, 45, -11, 4, -6, -8, -22),
        (-7, 43, 15, -3, 7, -6, -6),
        (-3, 26, 24, 6, 7, 3, 32),
        (-4, 14, 24, 3, 1, 10, 56),
        (-4, 14, 24, 3, 1, 10, 56),
        (-7, 22, 22, 4, 5, 8, 40),
    ],
    "MerryManC": [
        _GUARD["MerryManC"],
        (-4, 34, 15, 1, 7, 7, 13),
        (0, 18, 14, 0, 2, 10, 54),
        *[(0, 10, 13, 0, -4, 9, 76)] * 5,
        (0, 36, 26, 0, 5, 9, 12),
        (0, 38, 25, 0, 7, 7, 10),
        (0, 56, -8, 0, 5, -9, -33),
        (0, 52, 10, 0, 5, -9, -10),
    ],
}

# A short sword and buckler require a compact recovery, especially after
# crossing the shield. The first pose returns to the ordinary guard.
_TRAINER = {
    "StrikingLeftSmalltalk": [
        (4, 39, 12, 7, 6, -2),
        (6, 36, 21, 6, 8, -1),
        *[(-1, 30, 25, 2, 5, 9)] * 2,
        (-5, 29, 18, 2, 6, 7),
    ],
    "StrikingLowLeftSmalltalk": [
        (3, 37, 12, 6, 8, -2),
        (3, 29, 20, 6, 7, 0),
        *[(-3, 19, 24, 2, 1, 10)] * 2,
        (-7, 23, 18, 2, 4, 9),
    ],
    "BeingStunnedSword": [
        (-8, 36, 14, 3, 9, -2),
        (-9, 34, 13, 3, 9, -3),
        (-9, 34, 13, 3, 9, -3),
    ],
    "StrikingStraightSword": [
        (-9, 27, 12, 2, 7, 7),
        (-6, 31, 20, 2, 3, 10),
        *[(-4, 36, 24, 2, -2, 10)] * 2,
        (-7, 31, 16, 2, 3, 9),
    ],
    "StrikingDownSword": [
        (-9, 39, 11, 4, 9, -2),
        (-9, 43, 10, 5, 7, -5),
        (-6, 42, 11, 7, 7, -2),
        (-5, 34, 19, 4, 8, 5),
        *[(-5, 25, 23, 3, 3, 10)] * 2,
        (-8, 28, 17, 3, 6, 8),
    ],
}

_FORK = [
    _GUARD["MerryManB"],
    (-6, 37, 9, -9, 4, 1, 0),
    (-6, 36, 13, -8, 3, 5, 0),
    *[(3, 33, 15, -3, 1, 10, 0)] * 2,
    (2, 30, 9, 0, 1, 10, 0),
]


_SWING = {
    # Carry the club through the turn instead of snapping it toward the
    # torso while the far hand is occluded.
    ("MerryManC", "StrikingLeftSword"): [
        (-1, 41, 14, 3, 9, -1),
        (6, 48, 8, 6, 8, -3),
        (15, 48, -2, 6, 7, -4),
        (16, 45, 13, 8, 6, 0),
        (3, 32, 24, 2, 3, 10),
        (-5, 36, 17, 1, 9, 3),
    ],
    ("MerryManA", "StrikingLowLeftSmalltalk"): [
        (2, 30, 12, 6, 7, -3),
        (3, 26, 19, 7, 7, 1),
        *[(-3, 18, 22, 1, 3, 10)] * 2,
        (-6, 26, 16, 2, 6, 8),
    ],
    ("MerryManA", "StrikingLowRightSmalltalk"): [
        (-15, 34, 11, -7, 7, 0),
        (-14, 25, 19, -6, 6, 6),
        *[(-5, 17, 22, 0, 1, 10)] * 2,
        (-6, 26, 16, 2, 6, 8),
    ],
    ("Trainer", "StrikingRightSword"): [
        (-15, 36, 14, -6, 8, 1),
        (-17, 42, 10, -7, 7, -4),
        (-17, 44, 8, -4, 6, -7),
        (-18, 44, 10, -5, 8, -2),
        (-10, 37, 18, -6, 5, 7),
        (-6, 35, 23, 0, 3, 10),
        (-8, 30, 17, 2, 7, 7),
    ],
    ("Trainer", "StrikingLeftSword"): [
        (1, 35, 13, 6, 8, 1),
        (6, 43, 10, 7, 7, -3),
        (9, 46, 3, 6, 6, -5),
        (9, 45, 8, 8, 6, -1),
        (5, 40, 17, 6, 7, 4),
        (-3, 34, 23, 2, 3, 10),
        (-7, 29, 18, 2, 7, 7),
    ],
}


def world_at(actor, tracks, k):
    return actor.transforms({q: v[k] for q, v in tracks.items()})


def incline(actor, tracks, k, pitch):
    """Bend about the lower spine and carry attached equipment with it."""
    m = world_at(actor, tracks, k)
    hips = m[actor.names["Hips"], :3, :3]
    base = m[actor.names["Spine02"]]
    turn = Rotation.from_euler("x", pitch, degrees=True)
    local = np.linalg.solve(hips, turn.as_matrix() @ base[:3, :3])
    tracks["Spine02", "rotation"][k] = Rotation.from_matrix(local).as_quat()
    for part in ("Shield", "Bow", "Quiver", "Upper string", "Lower string"):
        if (part, "translation") in tracks:
            p = tracks[part, "translation"]
            q = tracks[part, "rotation"]
            p[k] = base[:3, 3] + turn.apply(p[k] - base[:3, 3])
            q[k] = (turn * Rotation.from_quat(q[k])).as_quat()


def reach(actor, world, bind, tracks, k, side, target, h):
    # Stable outward elbow pole prevents an overhead reach from inverting
    # the elbow as the wrist passes the shoulder.
    pole = np.array([-0.65 if side == "Right" else 0.65, -0.84, -0.38])
    result = arm_pose(actor, world, bind, h, side, target, pole)
    for (i, prop), matrix in result.items():
        tracks[actor.nodes[i].name, prop][k] = Rotation.from_matrix(matrix).as_quat()


def orientation(direction):
    # Keep the fork tines in the visible plane, preserve a level crossguard.
    x = unit(np.array([1.0, 0.0, 0.0]) - direction[0] * direction)
    if abs(direction[0]) > 0.95:
        x = unit(np.cross(direction, [0.0, 1.0, 0.0]))
    return Rotation.from_matrix(
        np.stack([x, direction, np.cross(x, direction)], axis=1)
    )


def repair(bank, action, actor, tracks):
    if bank in ("Allan", "Godwin") and action == "Special":
        fit(
            bank, next(c for c in actor.a.animations if c.name == action), actor, tracks
        )
        return
    if bank not in WEAPONS:
        return
    tool = WEAPONS[bank][0]
    if (tool, "translation") not in tracks:
        return
    count = len(tracks[tool, "translation"]) - 1
    execute = action == "ExecutingSword" and bank in _EXECUTE
    if execute:
        keys = _EXECUTE[bank]
    elif (bank, action) in _SWING:
        keys = [_GUARD[bank]] + [(*p, 0) for p in _SWING[bank, action]]
    elif bank == "Trainer" and action in _TRAINER:
        keys = [_GUARD[bank]] + [(*p, 0) for p in _TRAINER[action]]
    elif bank == "MerryManB" and action == "StrikingRightSmalltalk":
        keys = _FORK
    else:
        return
    if count != len(keys):
        raise ValueError(f"{bank} {action} has {count} poses, expected {len(keys)}")
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    scale = height(bank) / h
    if execute:
        # The previous generic execution rotated around the vertical axis
        # while the original stays planted and pitches over the victim.
        for value in tracks.values():
            value[:count] = value[0].copy()
    for k, key in enumerate(keys):
        if bank == "MerryManB" and action == "StrikingRightSmalltalk" and k != 1:
            continue
        if bank == "Trainer" and action == "BeingStunnedSword" and k > 0:
            continue
        p = np.array(key[:3]) / scale
        d = unit(np.array(key[3:6], float))
        if execute:
            incline(actor, tracks, k, key[6])
        world = world_at(actor, tracks, k)
        reach(
            actor,
            world,
            bind,
            tracks,
            k,
            "Right",
            p + (0.11 * d if tool == "Pole" else 0),
            h,
        )
        after = world_at(actor, tracks, k)
        grip = palm(actor, after, "Right", h)
        if tool == "Pole" or (execute and tool == "Club" and k >= 2):
            separation = 0.37 if tool == "Pole" else 0.095
            reach(actor, world, bind, tracks, k, "Left", grip - separation * d, h)
            after = world_at(actor, tracks, k)
            if tool == "Pole":
                left = palm(actor, after, "Left", h)
                d = unit(grip - left)
                grip = (grip + left) / 2 + 0.075 * d
        tracks[tool, "translation"][k] = grip
        tracks[tool, "rotation"][k] = orientation(d).as_quat()
    # Match the surrounding body to the original contour with the new
    # weapon fixed in place. The contact solve pins both nearby palms.
    fit(bank, next(c for c in actor.a.animations if c.name == action), actor, tracks)

"""Crossbow melee uses the stock itself for thrusts, sweeps and blocks.

The raising and lowering clips go between two ready grips. The sprite
never swaps the crossbow for a sword despite the generic action names.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from repair_ranged import _arm, _put, basis

# Measured in the original sixteen directions. Each entry describes the stock
# center in tenths of a sprite pixel, then top and muzzle axes in hundredths.
# Duplicate frames share a sample, including reverse and repeated attacks.
# The last three values are helmet centers in sprite pixels. Fit the limbs
# and stock to thin foreground and metal highlights, and the helmet to the
# common interior of the silhouettes. Resolve roll using adjacent frames.
_POSES = (
    (-37, 295, 86, -2, 98, 18, 47, -15, 87, -2, 41, 4),
    (-63, 291, 87, -4, 99, 9, 23, -8, 97, -3, 39, 5),
    (-90, 285, 78, -1, 100, 8, 5, -8, 100, -4, 37, 5),
    (-92, 298, 85, -3, 99, 15, 4, -15, 99, -2, 35, 2),
    (-93, 293, 83, -4, 99, 15, 17, -14, 98, -3, 36, 4),
    (-94, 287, 86, -5, 100, 6, 2, -6, 100, -4, 37, 7),
    (-115, 263, 95, 0, 96, 26, -13, -26, 96, -4, 37, 5),
    (-135, 243, 98, -1, 91, 42, -24, -41, 88, -2, 34, 2),
    (-141, 246, 96, -5, 92, 39, -31, -39, 87, -5, 37, 6),
    (-136, 243, 102, -3, 92, 39, -20, -38, 90, -5, 37, 6),
    (-91, 281, 82, -4, 99, 10, -3, -10, 99, -2, 35, 3),
    (-91, 278, 80, -4, 99, 11, 1, -11, 99, -4, 36, 5),
    (-93, 270, 82, -7, 99, 10, 5, -10, 99, -4, 35, 5),
    (-90, 274, 79, -4, 100, 7, 4, -7, 100, -4, 36, 5),
    (-87, 285, 85, -1, 99, 11, 2, -11, 99, -2, 35, 3),
    (-85, 284, 80, -2, 99, 13, 0, -13, 99, -4, 37, 6),
    (-92, 282, 83, -4, 98, 17, 6, -17, 98, -4, 36, 5),
    (-90, 274, 82, -5, 98, 18, 5, -18, 98, -4, 35, 6),
    (-90, 277, 81, -7, 99, 12, 5, -12, 99, -4, 36, 5),
    (-88, 292, 82, -5, 98, 19, 1, -19, 98, -4, 37, 6),
    (-98, 407, 68, 3, 56, -83, -15, 82, 55, -4, 37, 7),
    (-102, 357, 155, -36, 80, -48, 1, 52, 85, -5, 36, 9),
    (-55, 282, 229, -60, 80, -9, 20, 26, 95, -2, 32, 7),
    (-93, 281, 145, -21, 98, 3, 13, 0, 99, -5, 36, 8),
    (76, 317, 134, -56, 83, -2, 83, 56, 1, 1, 39, 7),
    (37, 289, 198, -25, 97, -6, 69, 22, 69, -1, 38, 10),
    (-42, 284, 236, 8, 99, -12, 16, 11, 98, -4, 37, 12),
    (-85, 267, 162, -5, 99, 16, 21, -15, 97, -2, 34, 5),
    (-85, 284, 104, 17, 95, -26, 19, 22, 96, -3, 37, 5),
    (-61, 299, 137, 32, 82, -48, 44, 32, 84, -1, 37, 6),
    (-1, 321, 141, 36, 66, -66, 56, 41, 71, 0, 35, 5),
    (-67, 298, 124, 27, 92, -27, 25, 21, 95, -2, 37, 6),
    (-71, 287, 105, -33, 94, -9, 39, 22, 89, -3, 38, 6),
    (-39, 282, 130, -71, 69, -12, 31, 47, 83, -2, 39, 5),
    (-12, 301, 142, -93, 36, 10, 31, 61, 73, -2, 38, 4),
    (-13, 289, 138, -42, 91, -7, 58, 32, 75, -1, 39, 6),
    (-120, 303, 37, 1, 82, -57, -35, 54, 77, -3, 37, 4),
    (-123, 279, 140, -29, 96, 2, -3, -3, 100, -3, 32, 5),
    (-57, 195, 215, -34, 88, 35, 28, -26, 92, -1, 28, 8),
    (-95, 256, 151, -15, 95, 25, 20, -22, 95, -3, 32, 5),
    (76, 294, 118, -66, 75, 1, 74, 65, 18, 1, 38, 7),
    (40, 234, 183, -24, 97, 10, 76, 13, 63, 0, 30, 5),
    (-28, 184, 222, 4, 99, 13, 26, -13, 96, -4, 29, 14),
    (-79, 222, 146, -9, 96, 28, 16, -26, 95, -4, 30, 3),
    (-81, 246, 103, -7, 97, 22, 13, -21, 97, -4, 37, 7),
    (-59, 212, 133, -1, 94, 33, 22, -32, 92, -1, 31, 2),
    (-30, 177, 138, 9, 96, 28, 28, -30, 91, -2, 29, 2),
    (-73, 227, 141, -8, 98, 20, 18, -18, 97, -2, 33, 5),
    (-70, 233, 123, -22, 88, 42, 42, -30, 86, -2, 31, 3),
    (-18, 144, 128, -39, 73, 56, 65, -22, 73, -1, 28, 4),
    (17, 139, 128, -25, 57, 78, 55, -58, 60, 1, 28, 4),
    (-33, 176, 123, -43, 84, 34, 31, -21, 93, 0, 31, 4),
    (-82, 277, 119, -7, 100, 7, 17, -5, 98, -4, 37, 6),
    (-65, 285, 156, -11, 98, 14, 19, -11, 97, -4, 35, 5),
    (-99, 292, 71, -4, 99, 16, 3, -16, 99, -5, 37, 5),
    (-110, 301, 84, 8, 99, -14, 12, 13, 98, -6, 37, 5),
    (-115, 320, 99, 8, 91, -41, 15, 39, 91, -7, 37, 4),
    (-94, 336, 92, -2, 98, 18, -12, -18, 98, -6, 37, 5),
    (-98, 285, 74, -2, 100, 7, 0, -7, 100, -5, 37, 5),
    (6, 311, 132, 19, 90, -40, 58, 22, 78, 1, 38, 6),
    (-182, 346, 131, -15, 62, -77, -78, 41, 47, -6, 40, 6),
    (-216, 365, 62, 32, 73, -60, -90, 44, 5, -5, 36, 3),
    (-230, 367, 1, 68, 73, -8, -70, 62, -34, -10, 39, 4),
    (-176, 339, 184, 56, 83, -2, -73, 50, 48, -6, 37, 8),
    (-30, 268, 272, 79, 61, -1, -14, 19, 97, 0, 32, 6),
    (57, 291, 172, -50, 74, 44, 72, 7, 69, 1, 38, 10),
    (134, 360, 64, 11, 72, -68, 88, 25, 41, 5, 39, 3),
    (183, 348, -42, -63, 15, -76, 70, 54, -47, 9, 38, -1),
    (179, 318, 147, 32, 45, -83, 84, 26, 47, 5, 34, 6),
    (-1, 269, 283, 89, 42, -19, 18, 5, 98, -2, 31, 10),
    (-16, 300, 201, 54, 81, -23, 49, -8, 87, 0, 35, 7),
    (-25, 270, 270, 78, 62, 5, -14, 9, 99, 0, 32, 6),
    (187, 354, 131, -36, 83, -42, 81, 50, 29, 4, 38, 8),
    (199, 356, 53, -37, 68, 63, 92, 35, 16, 6, 38, 7),
    (5, 272, 278, 88, 46, -12, 10, 5, 99, -2, 31, 10),
    (-143, 351, 222, -73, 33, -60, -46, 42, 79, -3, 32, 5),
    (-218, 403, 64, -2, 47, -88, -73, 60, 33, -4, 38, 7),
    (-125, 338, 88, 38, 90, 21, -25, -11, 96, -4, 39, 6),
    (-132, 351, 74, -10, 99, -6, -48, 1, 87, -7, 38, 4),
    (-158, 391, 24, 8, 82, -56, -57, 50, 65, -8, 38, 3),
    (-169, 381, -32, 65, 17, -74, -50, 82, -26, -8, 37, 4),
    (-157, 365, -68, 65, 27, -71, -71, 53, -46, -8, 36, 7),
    (-226, 336, 173, 22, 71, -67, -89, 42, 16, -4, 33, 9),
    (-31, 253, 309, 14, 99, 3, 2, -3, 100, -3, 37, 15),
    (-45, 265, 206, -1, 100, -10, 40, 9, 91, -3, 37, 12),
    (-14, 335, 101, -28, 96, -11, 60, 26, 75, -3, 40, 2),
    (48, 350, 54, -50, 84, -23, 62, 53, 58, -5, 38, -4),
    (49, 314, 52, -52, 82, -25, 59, 55, 59, -5, 34, -4),
    (37, 353, 110, -41, 91, 9, 78, 30, 55, -2, 40, 3),
    (41, 416, 149, -28, 95, -15, 84, 32, 43, 2, 43, 2),
    (-44, 358, 149, -10, 98, -15, 50, 18, 85, -1, 39, 2),
    (-68, 259, 74, -9, 88, 47, 16, -45, 88, -3, 37, 6),
    (-37, 228, 61, -14, 67, 73, 19, -71, 68, 1, 34, 2),
    (-55, 232, 73, -7, 66, 74, 21, -72, 66, 0, 34, 2),
    (-70, 231, 82, -11, 65, 75, 18, -73, 66, -1, 34, 3),
    (-83, 231, 92, -9, 68, 73, 18, -71, 68, -3, 34, 4),
    (-70, 259, 74, -18, 88, 43, 12, -42, 90, -1, 33, 2),
    (-48, 250, 73, -26, 75, 61, 12, -60, 79, 0, 32, 2),
    (-92, 251, 78, -10, 86, 50, 10, -49, 86, -2, 33, 1),
    (-84, 206, 61, -9, 68, 73, 9, -72, 68, -2, 33, 3),
    (-81, 289, 59, 10, 99, 1, 1, -1, 100, -2, 41, -1),
    (-152, 264, 18, -8, 93, 35, -54, -34, 77, -3, 42, -1),
    (-138, 259, 26, 7, 99, 12, -35, -9, 93, -2, 43, -4),
    (-108, 310, 94, 2, 82, 57, -19, -56, 81, -3, 41, 1),
    (-98, 275, 123, 14, 91, 40, 0, -40, 92, -2, 42, 6),
    (-88, 270, 149, 17, 91, 39, 1, -39, 92, 1, 42, 7),
    (-94, 276, 126, 16, 90, 40, -1, -41, 91, 0, 41, 5),
    (-11, 302, 77, 6, 97, 22, 60, -21, 77, -1, 42, 3),
)

_CLIPS = {
    "TransitionRaisingSword": (0, 1, 2),
    "TransitionLoweringSword": (2, 1, 0),
    "WaitingSword": (2, 3, 4, 5, 4, 3),
    "Provoking": (2, 6, 7, 8, 9, 8, 6),
    "WalkingSword": (10, 11, 12, 13, 14),
    "WalkingBackwardsSword": (14, 13, 12, 11, 10),
    "StrafingRightSword": (2, 15, 16, 17, 18, 19),
    "StrafingLeftSword": (19, 18, 17, 16, 15, 2),
    "StrikingRightSmalltalk": (2, 20, 21, 22, 22, 23),
    "StrikingLeftSmalltalk": (2, 24, 25, 26, 26, 27),
    "ParryingRightSmalltalk": (2, 28, 29, 30, 30, 31),
    "ParryingLeftSmalltalk": (2, 32, 33, 34, 34, 35),
    "StrikingLowRightSmalltalk": (2, 36, 37, 38, 38, 39),
    "StrikingLowLeftSmalltalk": (2, 40, 41, 42, 42, 43),
    "ParryingLowRightSmalltalk": (2, 44, 45, 46, 46, 47),
    "ParryingLowLeftSmalltalk": (2, 48, 49, 50, 51, 51),
    "StrikingStraightSword": (2, 52, 53, 53, 52, 2),
    "StrikingStraightStrongSword": (2, 54, 55, 56, 56, 57, 58),
    "StrikingRightSword": (59, 60, 61, 62, 62, 63, 64, 65),
    "StrikingLeftSword": (59, 66, 66, 67, 67, 68, 69, 70),
    "StrikingRoundRightSword": (59, 60, 61, 62, 63, 71, 72, 73, 65, 59),
    "StrikingRoundLeftSword": (59, 66, 66, 67, 68, 69, 74, 75, 76, 77),
    "StrikingSemiroundRightSword": (59, 60, 61, 62, 63, 71, 72, 73, 65, 59),
    "StrikingSemiroundLeftSword": (59, 66, 66, 67, 68, 69, 74, 75, 76, 77),
    "ExecutingSword": (2, 78, 79, 80, 81, 82, 83, 83, 84),
    "StrikingDownSword": (2, 36, 37, 38, 38, 39),
    "Menacing": (38,),
    "TransitionWaitingSwordMenacing": (10, 37, 38),
    "TransitionMenacingWaitingSword": (38, 39, 10),
    "TransitionWaitingSwordParryingSword": (85, 86, 87),
    "TransitionParryingSwordWaitingSword": (87, 86, 85),
    "ParryingSword": (87,),
    "ParryingLowSword": (87, 88, 88, 89, 89, 90, 2),
    "BeingWeakSword": (91, 92, 93, 94, 95, 94, 93, 92, 91),
    "BeingHitSword": (2, 96, 97, 96),
    "BeingStunnedSword": (2, 98, 99, 98),
    "ExtractingArrowSword": (100, 101, 102, 101, 100, 103, 104, 105, 106, 107, 1, 2),
}


def _stance(actor, tracks, k, world, target):
    # Lower the pelvis for the low guards and thrusts. Hold the original
    # ankle positions and orientations to keep the feet planted.
    head = world[actor.names["Head"], :3, 3]
    delta = (target - head) * [0.44, 0.56, 0.4]
    delta[1] = min(0, max(-0.225, delta[1]))
    delta[[0, 2]] = delta[[0, 2]].clip(-0.09, 0.09)
    delta[[0, 2]] *= min(1, -delta[1] * 18)
    tracks["Hips", "translation"][k] += delta * 100
    root = world[actor.names["Hips"], :3, :3]
    for side, sign in (("Left", 1), ("Right", -1)):
        high, low, foot = [
            world[actor.names[side + j]] for j in ("UpLeg", "Leg", "Foot")
        ]
        origin = high[:3, 3] + delta
        u = low[:3, 3] - high[:3, 3]
        v = foot[:3, 3] - low[:3, 3]
        a, b = np.linalg.norm(u), np.linalg.norm(v)
        dest = foot[:3, 3] - origin
        axis = unit(dest)
        length = np.clip(np.linalg.norm(dest), abs(a - b) + 0.0001, a + b - 0.0001)
        along = (length**2 + a * a - b * b) / (2 * length)
        pole = u - axis * (axis @ u) + np.array([0.032 * sign, 0, 0.048])
        upper = axis * along + unit(pole - axis * (axis @ pole)) * np.sqrt(
            max(0, a * a - along * along)
        )
        lower = axis * length - upper
        thigh = align(u, upper) @ high[:3, :3]
        shin = align(v, lower) @ low[:3, :3]
        for joint, parent, child in (
            ("UpLeg", root, thigh),
            ("Leg", thigh, shin),
            ("Foot", shin, foot[:3, :3]),
        ):
            tracks[side + joint, "rotation"][k] = Rotation.from_matrix(
                np.linalg.solve(parent, child)
            ).as_quat()
    spine = world[actor.names["Spine02"], :3, 3]
    current = head - spine
    desired = target - spine - delta
    tilt = align(current, current * 0.5 + desired * 0.5)
    key = "Spine02", "rotation"
    rot = Rotation.from_quat(tracks[key][k]).as_matrix()
    tracks[key][k] = Rotation.from_matrix(
        np.linalg.solve(root, tilt @ root @ rot)
    ).as_quat()
    return actor.transforms({a: v[k] for a, v in tracks.items()})


def _grasp(actor, world, side, goal):
    arm, fore, hand = [
        world[actor.names[side + j], :3, 3] for j in ("Arm", "ForeArm", "Hand")
    ]
    reach = np.linalg.norm(arm - fore) + np.linalg.norm(fore - hand) + 0.031 * 1.76
    distance = np.linalg.norm(goal - arm)
    return arm + (goal - arm) * (reach / distance) if distance > reach else goal


def repair(bank, action, actor, tracks):
    if not bank.startswith("Crossbowman") or action not in _CLIPS:
        return
    frames = _CLIPS[action]
    if len(frames) != len(tracks["Crossbow", "translation"]) - 1:
        raise ValueError(f"{bank}/{action}: unexpected length")
    bind = actor.transforms()
    last = None
    for k, index in enumerate(frames):
        mark = np.array(_POSES[index], float)
        center = mark[:3] / 320
        axes = basis(mark[3:6], mark[6:9])
        if last is not None and axes[:, 1] @ last[:, 1] < 0:
            axes[:, :2] *= -1
        last = axes
        world = actor.transforms({a: v[k] for a, v in tracks.items()})
        world = _stance(actor, tracks, k, world, mark[9:] / 32)
        # Strike with the right arm while the free hand counterbalances.
        swing = index in range(59, 85) or 20 <= index <= 27 or 36 <= index <= 43
        support = (
            not swing and index not in range(6, 10) and index not in range(101, 107)
        )
        if swing:
            root = world[actor.names["Hips"], :3, :3]
            shoulder_line = (
                world[actor.names["LeftArm"], :3, 3]
                - world[actor.names["RightArm"], :3, 3]
            )
            yaw = np.arctan2(-shoulder_line[2], shoulder_line[0])
            # Turn the right shoulder toward the contact point. The legs
            # retain the action's moving foot targets.
            target = np.clip(np.arctan2(center[0], center[2]) + 0.85, -0.9, 1.9)
            delta = Rotation.from_euler("y", target - yaw).as_matrix()
            key = "Spine02", "rotation"
            q = Rotation.from_quat(tracks[key][k]).as_matrix()
            tracks[key][k] = Rotation.from_matrix(
                np.linalg.solve(root, delta @ root @ q)
            ).as_quat()
            world = actor.transforms({a: v[k] for a, v in tracks.items()})
        grip = -0.21 if swing else -0.105
        offset = grip * axes[:, 2] - 0.031 * axes[:, 1]
        support_offset = 0.105 * axes[:, 2] - 0.031 * axes[:, 1]
        # Project the two grip positions to a shared feasible stock center.
        # Solving each arm independently otherwise leaves the support hand
        # several centimeters away from the wood on low guards.
        for _ in range(8 if support else 1):
            if support:
                center = (
                    _grasp(actor, world, "Left", center + support_offset)
                    - support_offset
                )
            center = _grasp(actor, world, "Right", center + offset) - offset
        _arm(
            actor,
            tracks,
            world,
            bind,
            1.76,
            k,
            "Right",
            center + offset,
            index in (62, 80, 81),
        )
        if support:
            _arm(actor, tracks, world, bind, 1.76, k, "Left", center + support_offset)
        elif swing:
            hips = world[actor.names["Hips"], :3, 3]
            _arm(
                actor, tracks, world, bind, 1.76, k, "Left", hips + [0.24, -0.05, 0.08]
            )
        _put(tracks, k, "Crossbow", center, axes)
        tracks["Crossbow", "scale"][k] = 0.90

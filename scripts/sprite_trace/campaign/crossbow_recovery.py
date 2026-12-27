"""Refit the Crossbowman rig to stock landmarks measured in sixteen sprite views.

Run from the campaign workspace with separate input and output GLB folders.
Each palette variant uses its own starting posture and the same weapon paths.
"""

import argparse
from pathlib import Path

import numpy as np
from armfit import arm_pose, unit
from batches import height
from reconstruct_bow import _crossbow, _initialize
from refine_ranged import _grasp, _stance
from repair_cast import refit, tracks_for
from scipy.spatial.transform import Rotation

# Center in hundredths of a native pixel, then muzzle and limb axes scaled by
# 100. Fit the wood, stirrup and curved limbs to foreground in all directions.
# Resolve the symmetric limbs' signs across adjacent samples. Ease the first
# two stand-up samples to limit tip travel across their one-tick interval.
# Repeated and reversed sprite frames share a single landmark.
_POSES = (
    # 0  WaitingUpright
    (-54, 2925, 811, 71, -13, 70, 71, 11, -70),
    (-45, 2925, 816, 71, -12, 69, 70, 11, -70),
    (-52, 2933, 831, 70, -12, 70, 71, 11, -70),
    (-48, 2945, 827, 72, -12, 69, 70, 10, -71),
    # 4  WalkingUpright
    (-126, 2646, 1149, 67, -35, 66, 72, 9, -69),
    (-128, 2679, 1144, 66, -35, 67, 73, 8, -68),
    (-127, 2704, 1128, 65, -34, 68, 74, 7, -67),
    (-125, 2730, 1126, 66, -35, 67, 73, 8, -68),
    (-121, 2746, 1118, 66, -34, 67, 73, 8, -68),
    (-120, 2763, 1120, 66, -36, 66, 72, 9, -69),
    (-122, 2767, 1112, 67, -36, 65, 72, 9, -69),
    (-118, 2735, 1088, 67, -34, 66, 73, 9, -68),
    (-114, 2713, 1082, 66, -34, 67, 73, 8, -68),
    (-121, 2698, 1083, 67, -34, 66, 72, 9, -69),
    (-120, 2671, 1078, 66, -35, 66, 72, 8, -68),
    (-117, 2697, 1082, 66, -35, 67, 73, 9, -68),
    (-116, 2718, 1086, 66, -34, 66, 73, 9, -68),
    (-112, 2724, 1086, 66, -34, 67, 73, 8, -68),
    (-125, 2755, 1107, 66, -35, 66, 73, 9, -68),
    (-121, 2759, 1114, 67, -35, 66, 72, 9, -68),
    (-126, 2757, 1128, 66, -35, 67, 73, 8, -68),
    (-130, 2732, 1134, 65, -35, 68, 74, 8, -67),
    (-131, 2709, 1131, 65, -35, 67, 73, 7, -68),
    (-126, 2690, 1146, 65, -37, 66, 73, 9, -67),
    # 24  WalkingAlerted
    (-883, 3019, 892, 13, -9, 99, 99, 4, -12),
    (-888, 3043, 892, 12, -9, 99, 99, 4, -11),
    (-888, 3081, 898, 13, -10, 99, 99, 4, -12),
    (-887, 3093, 897, 13, -10, 99, 99, 3, -13),
    (-884, 3121, 893, 13, -10, 99, 99, 3, -13),
    (-882, 3119, 894, 13, -10, 99, 99, 4, -13),
    (-886, 3097, 892, 13, -9, 99, 99, 4, -12),
    (-889, 3079, 894, 12, -10, 99, 99, 4, -12),
    (-888, 3027, 893, 9, -8, 99, 100, 3, -9),
    (-882, 3010, 898, 13, -9, 99, 99, 4, -13),
    (-888, 2995, 898, 13, -11, 99, 99, 4, -12),
    (-883, 3006, 893, 13, -10, 99, 99, 4, -13),
    (-887, 3017, 896, 12, -9, 99, 99, 4, -12),
    (-890, 3037, 891, 11, -10, 99, 99, 4, -11),
    (-891, 3062, 892, 11, -10, 99, 99, 5, -10),
    (-906, 3075, 899, 8, -11, 99, 100, 4, -8),
    (-891, 3080, 895, 12, -11, 99, 99, 4, -11),
    (-889, 3049, 890, 12, -9, 99, 99, 4, -12),
    (-886, 3033, 889, 11, -9, 99, 99, 3, -10),
    (-886, 3030, 891, 12, -9, 99, 99, 4, -11),
    # 44  RunningUpright
    (-116, 3070, 1234, 70, -6, 72, 71, 22, -67),
    (-185, 2913, 1204, 61, -8, 79, 79, 21, -58),
    (-255, 2777, 1181, 53, -13, 84, 84, 21, -50),
    (-303, 2732, 1143, 47, -15, 87, 88, 20, -44),
    (-387, 2754, 1114, 40, -18, 90, 91, 19, -36),
    (-308, 2750, 1147, 47, -14, 87, 88, 19, -44),
    (-237, 2803, 1181, 58, -11, 81, 81, 21, -55),
    (-197, 2956, 1209, 64, -9, 77, 76, 20, -61),
    (-119, 3063, 1235, 69, -6, 72, 71, 22, -67),
    (-61, 2925, 1266, 75, -3, 66, 65, 20, -73),
    (1, 2720, 1314, 81, -3, 59, 58, 18, -79),
    (79, 2653, 1340, 86, 1, 51, 51, 14, -85),
    (156, 2602, 1388, 88, 1, 48, 48, 9, -87),
    (77, 2661, 1332, 86, 0, 51, 50, 14, -85),
    (-2, 2739, 1311, 81, -3, 59, 58, 16, -80),
    (-48, 2936, 1273, 76, -3, 65, 65, 19, -74),
    # 60  ClimbingLadderUp
    (-342, 4690, 1333, 56, 68, 47, 16, 47, -87),
    (-244, 4310, 1310, 61, 69, 39, 10, 41, -90),
    (-260, 4059, 1204, 50, 80, 34, 8, 34, -94),
    (-202, 3853, 1235, 40, 77, 50, -53, 64, -55),
    (-243, 3811, 1335, 42, 75, 50, -49, 66, -57),
    (-241, 3824, 1215, 38, 75, 54, -45, 66, -60),
    (-269, 3805, 1125, 40, 73, 56, -42, 69, -59),
    (-298, 4073, 1211, 43, 81, 40, -17, 50, -85),
    (-342, 4139, 1004, 54, 81, 22, -13, 34, -93),
    (-258, 4273, 1320, 57, 76, 30, -3, 39, -92),
    (-258, 4481, 1483, 60, 72, 35, 11, 36, -93),
    (-286, 4568, 1447, 59, 69, 41, 13, 43, -89),
    # 72  BeingLiftedLittleJohn
    (-2300, 2400, -200, 87, 43, 14, 12, 2, -94),
    (-775, 4476, 534, 71, 68, -19, -60, 44, -67),
    (-605, 3417, 2318, 94, -33, -11, 33, 94, 5),
    (-896, 3277, 1764, 85, -52, 4, 47, 80, 36),
    (-1323, 3610, 672, 65, -68, 33, 51, 72, 48),
    # 77  StandingUp
    (-500, 1100, -250, 70, 62, 30, 20, 4, -98),
    (-700, 1600, 530, 24, 71, 67, 94, -23, 25),
    (-546, 1586, 1530, 16, 25, 95, 93, -36, -6),
    (18, 1722, 2301, 46, -9, 88, 79, -40, -46),
    (72, 2291, 1954, 56, -13, 82, 78, -25, -57),
    (13, 2390, 1373, 66, -16, 73, 73, -7, -68),
    # 83  StandingUpSword
    (-635, 2901, 943, 31, -10, 95, 95, 7, -30),
    (-885, 2892, 897, 13, -10, 99, 99, 4, -13),
    # 85  DyingUpright
    (276, 2762, 1307, 78, 37, 50, 60, -27, -75),
    (476, 2476, 906, 71, 68, 19, 56, -38, -74),
    (424, 1795, 1333, 80, 12, 58, 59, -8, -80),
    (505, 1977, 1382, 77, 26, 58, 63, -19, -75),
    (547, 2102, 1252, 77, 33, 54, 61, -16, -77),
    (126, 1412, 2391, 74, 22, 63, 56, -63, -69),
    (134, 323, 3027, 86, 14, 49, 43, 32, -84),
    (344, 145, 3237, 96, 1, 27, 27, -5, -96),
    # 93  Rolling
    (-355, 1538, 349, 87, 2, 50, 46, 37, -81),
    (-264, 1697, -910, 91, 39, 12, 40, -79, -46),
    (-209, 707, -593, 88, 30, -38, 48, -51, 71),
    (-121, 394, 323, 94, -1, -34, 34, 23, 91),
    # 97  WaitingAlerted
    (-889, 2895, 903, 12, -9, 99, 99, 4, -12),
    (-909, 2908, 924, 13, -10, 99, 99, 4, -13),
    (-935, 2916, 945, 11, -10, 99, 99, 4, -11),
    # 100  TransitionEquipBow
    (-356, 2917, 926, 54, -11, 83, 84, 8, -54),
    # 101  TransitionWaitingUprightWalkingUpright
    (-103, 2823, 1014, 68, -22, 70, 72, 8, -68),
    # 102  TransitionWalkingUprightWaitingUpright
    (-81, 2806, 954, 69, -23, 69, 72, 10, -69),
    # 103  TransitionRunningUprightWalkingUpright
    (-219, 3350, 985, 59, 31, 74, 76, 9, -64),
    (-191, 3355, 804, 59, 33, 73, 76, 7, -65),
    # 105  TransitionWalkingUprightRunningUpright
    (-135, 2826, 1187, 70, -23, 67, 71, 16, -68),
    # 106  TransitionRunningUprightWaitingUpright
    (-116, 3071, 1236, 70, -6, 72, 71, 22, -67),
    (-170, 3187, 1164, 65, 12, 75, 73, 18, -66),
    (-222, 3408, 792, 56, 41, 72, 78, 4, -63),
    (-119, 3217, 824, 62, 20, 76, 76, 9, -65),
    # 110  TransitionWaitingAlertedWalkingAlerted
    (-888, 2963, 896, 13, -10, 99, 99, 4, -13),
    # 111  TransitionWaitingUprightClimbingLadderUp
    (-86, 3736, 1436, 67, 32, 67, 46, -88, -4),
)

_PATHS = {
    "WaitingUpright": ("idle", (0, 1, 2, 3, 2, 1)),
    "WaitingUprightBored": ("idle", (0, 1, 2, 3, 2, 1)),
    "WalkingUpright": (
        "walk",
        (
            4,
            4,
            5,
            6,
            7,
            8,
            9,
            10,
            11,
            12,
            13,
            14,
            14,
            15,
            16,
            17,
            18,
            19,
            20,
            21,
            22,
            23,
        ),
    ),
    "WalkingAlerted": (
        "alert",
        (
            24,
            25,
            25,
            26,
            27,
            28,
            29,
            30,
            31,
            32,
            33,
            34,
            35,
            35,
            36,
            37,
            38,
            39,
            40,
            41,
            42,
            43,
        ),
    ),
    "RunningUpright": (
        "run",
        (
            44,
            44,
            45,
            45,
            46,
            46,
            47,
            47,
            48,
            48,
            49,
            49,
            50,
            50,
            51,
            51,
            52,
            52,
            53,
            53,
            54,
            54,
            55,
            55,
            56,
            56,
            57,
            57,
            58,
            58,
            59,
            59,
        ),
    ),
    "ClimbingLadderUp": ("climb", (60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71)),
    "ClimbingLadderUpAlerted": (
        "climb",
        (60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71),
    ),
    "ClimbingLadderDown": ("climb", (71, 70, 69, 68, 67, 66, 65, 64, 63, 62, 61, 60)),
    "ClimbingLadderDownAlerted": (
        "climb",
        (71, 70, 69, 68, 67, 66, 65, 64, 63, 62, 61, 60),
    ),
    "BeingLiftedLittleJohn": ("lift", (72, 73, 74, 75, 76)),
    "BeingDroppedLittleJohn": ("lift", (76, 75, 74, 73, 72)),
    "BeingCarriedLittleJohn": ("lift", (76,)),
    "StandingUp": ("stand", (77, 78, 79, 80, 81, 82, 0)),
    "StandingUpSword": ("stand", (77, 78, 79, 80, 81, 82, 0, 83, 84)),
    "StandingUpBow": ("stand", (77, 78, 79, 80, 81, 82, 0, 83, 84)),
    "DyingUpright": ("die", (85, 86, 87, 88, 89, 90, 91, 92)),
    "DyingSword": ("die", (85, 86, 87, 88, 89, 90, 91, 92)),
    "DyingBow": ("die", (85, 86, 87, 88, 89, 90, 91, 92)),
    "Rolling": ("roll", (93, 94, 95, 96)),
    "WalkingStairs": ("walk", (6, 7, 8, 9, 10, 11, 16, 17, 18, 19, 20, 21)),
    "WalkingStairsAlerted": ("alert", (26, 27, 28, 29, 30, 31, 32, 33, 38, 39, 40, 41)),
    "Turning": ("walk", (5, 6, 7, 8, 15, 16, 17, 18)),
    "TurningAlerted": ("alert", (28, 29, 30, 31, 38, 39, 40, 41)),
    "WaitingAlerted": ("alert", (84, 97, 98, 99, 98, 97)),
    "TransitionEquipBow": ("equip", (84, 83, 100, 83, 84)),
    "TransitionUnequipBow": ("equip", (84, 83, 100, 83, 84)),
    "TransitionWaitingUprightBoredWaitingUpright": ("ready", (0, 0)),
    "TransitionWaitingUprightWaitingUprightBored": ("ready", (0, 0)),
    "TransitionWaitingUprightWalkingUpright": ("ready", (0, 101)),
    "TransitionWalkingUprightWaitingUpright": ("ready", (102, 0)),
    "TransitionRunningUprightWalkingUpright": ("ready", (103, 104, 0)),
    "TransitionWalkingUprightRunningUpright": ("ready", (101, 105)),
    "TransitionRunningUprightWaitingUpright": (
        "ready",
        (106, 107, 103, 108, 104, 109, 0),
    ),
    "TransitionWaitingUprightRunningUpright": ("ready", (101, 105)),
    "TransitionWaitingAlertedWalkingAlerted": ("alert", (84, 110)),
    "TransitionWalkingAlertedWaitingAlerted": ("alert", (110, 84)),
    "TransitionRunningAlertedWalkingAlerted": ("ready", (103, 104, 110)),
    "TransitionWalkingAlertedRunningAlerted": ("ready", (110, 105)),
    "TransitionRunningAlertedWaitingAlerted": (
        "ready",
        (106, 107, 103, 108, 104, 109, 84),
    ),
    "TransitionWaitingAlertedRunningAlerted": ("ready", (110, 105)),
    "TransitionWaitingUprightClimbingLadderUp": ("mount", (0, 111)),
    "TransitionClimbingLadderDownWaitingUpright": ("mount", (111, 0)),
    "TransitionWaitingUprightClimbingLadderUpAlerted": ("mount", (84, 111)),
    "TransitionClimbingLadderDownWaitingUprightAlerted": ("mount", (111, 0)),
    "BeingDead": ("die", (92,)),
    "BeingDeadSword": ("die", (92,)),
    "BeingDeadBow": ("die", (92,)),
}


def targets(bank):
    return set(_PATHS) if bank in {f"Crossbowman0{i}" for i in range(6)} else set()


def _pose(index):
    row = np.array(_POSES[index], dtype=float) / 100
    forward = unit(row[3:6])
    up = unit(np.cross(forward, row[6:9]))
    return row[:3], np.column_stack((np.cross(up, forward), up, forward))


def _world(actor, tracks, i):
    return actor.transforms({key: value[i] for key, value in tracks.items()})


def _brace(actor, tracks, i, world, px, action, group, alert):
    # Lower the torso while fixing both ankles. Rotate into the sight line
    # before solving the arm reaches so the support hand can clear the body.
    level = 41 if group in ("walk", "run", "alert") else 42
    if action == "TransitionRunningAlertedWalkingAlerted" and i == 2:
        level = 40.8
    head = actor.names["Head"]
    lower = np.clip((world[head, 1, 3] * px - level) / 0.56, 0, 9)
    shift = np.array([-1.0, -lower, 1.2])
    if alert:
        shoulder = (
            world[actor.names["LeftArm"], :3, 3] - world[actor.names["RightArm"], :3, 3]
        )
        yaw = np.arctan2(-shoulder[2], shoulder[0])
        key = "Spine02", "rotation"
        axis = world[actor.names["Hips"], :3, :3]
        correction = Rotation.from_euler("y", -0.83 - yaw).as_matrix()
        rotation = Rotation.from_quat(tracks[key][i]).as_matrix()
        tracks[key][i] = Rotation.from_matrix(
            np.linalg.solve(axis, correction @ axis @ rotation)
        ).as_quat()
        world = _world(actor, tracks, i)
        shift[0] = -0.3
    return _stance(actor, tracks, i, world, world[head, :3, 3] + shift / px)


def _grips(action, group, k, mounting):
    # Signed distances along the stock in native pixels. The right hand
    # carries the weapon alone while the left seeks the next ladder rung.
    if group == "climb" or mounting:
        return {"Right": -1.9 if mounting else -3}
    if group == "die" and k >= 5:
        return {"Right": -4.5} if k == 5 else {}
    if group == "stand" and k < 4:
        if action == "StandingUpSword" and k < 3:
            return {"Right": -3.6, "Left": 6}
        return {"Right": -3.6}
    return {"Right": -3.3 if action == "WaitingAlerted" else -4.5, "Left": 4.5}


def _fit_arm(actor, tracks, i, world, bind, size, side, goal, group, k, alert):
    sign = 1 if side == "Left" else -1
    pole = [sign, -0.6, -0.6]
    if group == "roll":
        # A fixed world elbow pole twists the upper arm as the soldier inverts.
        spine = actor.names["Spine02"]
        frame = world[spine] @ np.linalg.inv(bind[spine])
        bind = frame @ bind
        pole = frame[:3, :3] @ pole
    elif alert:
        pole = [-0.5, -1, -1.15] if sign < 0 else [1, -0.55, 0.25]
    elif group == "climb":
        pole = [-1, -1, 0.1]
    elif group == "lift":
        pole = [sign, 0, 0.7] if k == 0 else [sign, 0.3, -0.4]
    elif group == "stand" and k < 4:
        pole = [sign, -0.5, 0.1]
    fit = arm_pose(actor, world, bind, size, side, goal, np.array(pole))
    for (j, kind), matrix in fit.items():
        key = actor.nodes[j].name, kind
        if key in tracks:
            tracks[key][i] = Rotation.from_matrix(matrix).as_quat()


def hook(bank, clip, actor, tr, original):
    action = clip.name
    if action not in targets(bank):
        return
    group, path = _PATHS[action]
    n = len(clip.extras["frames"])
    if n != len(path):
        raise ValueError(f"{bank}/{action} requires {len(path)} poses")
    if action == "WaitingUprightBored":
        # These two six-key cycles have identical source sprites but their
        # preliminary armatures lean in different directions.
        idle = next((c for c in actor.a.animations if c.name == "WaitingUpright"), None)
        if idle is None or len(idle.extras["frames"]) != n:
            raise ValueError(
                f"{bank}/{action} requires the matching WaitingUpright reference"
            )
        for key, value in tracks_for(actor, idle).items():
            if key in tr:
                tr[key][:] = value
    if ("Crossbow", "translation") not in tr:
        _initialize(tr, "Crossbow", n)
    bind = actor.transforms()
    size = np.ptp(actor.v[:, 1])
    px = height(bank) / size
    for i, index in enumerate(path):
        center, axes = _pose(index)
        k = i
        if group == "lift":
            k = _PATHS["BeingLiftedLittleJohn"][1].index(index)
        elif group == "die":
            k = _PATHS["DyingUpright"][1].index(index)
        mounting = group == "mount" and axes[1, 2] > 0
        alert = group == "alert" or (
            group in ("ready", "mount", "equip") and axes[0, 2] < 0.4
        )
        world = _world(actor, tr, i)
        # Preserve the ladder mount's original toe height and hip offset.
        if not mounting and group in (
            "idle",
            "walk",
            "run",
            "alert",
            "ready",
            "equip",
            "mount",
        ):
            world = _brace(actor, tr, i, world, px, action, group, alert)
        elif group == "stand" and k in (3, 4, 5):
            head = world[actor.names["Head"], :3, 3]
            shift = np.array([-1, -3 if k == 3 else -5, 1.5])
            world = _stance(actor, tr, i, world, head + shift / px)
        if action == "WaitingAlerted":
            center += [1.5, 1.3, 2.4]
        center /= px
        offsets = {
            side: (grip * axes[:, 2] - 0.9 * axes[:, 1]) / px
            for side, grip in _grips(action, group, k, mounting).items()
        }
        # Project one shared stock center into both arms' reachable regions.
        # Before rising, leave the rear grip free to slide as the left
        # hand catches the forward grip on the melee recovery.
        fixed = len(offsets) == 2 and not (group == "stand" and k < 4)
        for _ in range(7 if fixed else 1):
            for side, offset in offsets.items():
                center = _grasp(actor, world, side, center + offset) - offset
        if mounting:
            offsets["Left"] = np.array([7.5, 33.6, 12.5]) / px - center
        for side, offset in offsets.items():
            _fit_arm(
                actor, tr, i, world, bind, size, side, center + offset, group, k, alert
            )
        tr["Crossbow", "scale"][i] = 0.924
        tr["Crossbow", "translation"][i] = center
        tr["Crossbow", "rotation"][i] = Rotation.from_matrix(axes).as_quat()
    _crossbow(action, tr, n)


def main():
    from pixel_guard import rejected

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    for bank in args.banks:
        if not targets(bank):
            parser.error(f"Unsupported bank {bank}")
        file = bank + ".glb"
        output = args.destination / file
        refit(args.source / file, output, only=targets(bank), hook=hook, isolated=True)
        problems = rejected(bank, args.source / file, output)
        if problems:
            raise ValueError(f"{bank}: rejected candidate {problems}")


if __name__ == "__main__":
    main()

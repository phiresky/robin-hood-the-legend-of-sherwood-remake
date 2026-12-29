"""Per-pose directional guides for Tuck’s weapon and free-hand actions."""

import numpy as np

# Upper-body yaw, pitch, roll, then the right grip and free hand centers in pixels.
# Anchors are based on distinct skin highlights triangulated across 16 views.
# Where an arm is occluded, constrain the elbow to the open side of the torso.
LEFT = [
    (38, 17, 7, [5, 25, 18], [13, 22, 9]),
    (65, 12, 4, [14, 29, 9], [14, 22, 1]),
    (82, 10, 4, [14, 32, 1], [14, 24, -6]),
    (72, 21, -6, [10, 27, 15], [20, 20, -1]),
    (9, 54, -13, [1, 25, 28], [16, 17, 12]),
    (-35, 18, -9, [-16, 33, -1], [0, 17, 21]),
    (-53, 12, -9, [-12, 34, -10], [-7, 21, 21]),
    (-31, 9, -5, [-19, 31, -4], [1, 18, 21]),
    (5, 6, 2, [-18, 27, 9], [15, 16, 11]),
]
RIGHT = [
    (4, 12, 6, [-17, 30, 11], [0, 20, 14]),
    (-18, 12, 15, [-19, 35, 2], [-8, 22, 13]),
    (-24, 14, 18, [-18, 37, -1], [-10, 21, 13]),
    (-16, 20, 23, [-20, 33, 16], [1, 21, 18]),
    (8, 47, 13, [-2, 22, 25], [12, 26, 12]),
    (62, 18, 0, [14, 26, 15], [15, 27, -1]),
    (77, 8, 2, [16, 32, 4], [12, 27, -11]),
    (66, 7, -4, [15, 29, 12], [15, 25, -11]),
    (45, 9, 0, [2, 24, 20], [18, 21, -6]),
]
EXECUTE = {
    7: (28, -5, 3, [5, 36, 7], [11, 29, 6]),
    11: (69, 7, 0, [16, 28, 7], [21, 20, -6]),
    12: LEFT[1],
    13: LEFT[2],
    14: LEFT[3],
    15: (40, 31, 2, [-1, 28, 28], [15, 21, -4]),
    16: (40, 31, 2, [-1, 28, 28], [15, 21, -4]),
    17: LEFT[5],
    18: LEFT[5],
    19: LEFT[6],
    20: LEFT[7],
}

DRAW = {
    4: (33, 10, 0, [6, 29, 16], [15, 26, -4]),
    5: (42, 4, 0, [10, 32, 13], [16, 29, -12]),
    6: (45, 10, -4, [7, 30, 17], [17, 27, -10]),
    7: (39, 13, 1, [2, 27, 19], [18, 24, -8]),
    8: (35, 14, 6, [-4, 25, 19], [19, 21, -4]),
    9: (32, 14, 8, [-10, 24, 17], [19, 18, -2]),
}
QUICK = {
    1: (52, 6, 0, [11, 30, 10], [17, 23, -9]),
    2: (48, 14, 2, [10, 29, 21], [16, 22, -8]),
    3: EXECUTE[15],
    4: EXECUTE[16],
    5: (37, 18, 4, [-5, 25, 24], [18, 20, -3]),
}
EAT = [
    ([-9, 28, 6], [9, 28, 6]),
    ([-7, 30, 11], [3, 28, 11]),
    ([-12, 26, 5], [12, 25, 6]),
    ([-6, 32, 14], [1, 29, 13]),
    ([-6, 36, 10], [3, 32, 12]),
    ([-7, 38, 5], [8, 37, 4]),
    ([-6, 39, 5], [7, 37, 5]),
    ([-6, 41, 6], [6, 37, 6]),
    ([-5, 41, 6], [7, 37, 6]),
    ([-5, 41, 6], [6, 38, 5]),
    ([-4, 41, 6], [5, 38, 6]),
    ([-7, 35, 12], [6, 33, 9]),
]


def guides(spans):
    """Match the repeated strike, draw and lunge frames across actions."""
    rows = {}

    def add(action, k, pose):
        sl = spans[action]
        if sl.start + k >= sl.stop:
            raise ValueError(f"Missing native pose {action} {k}")
        rows[sl.start + k] = pose

    for side, poses in (("Left", LEFT), ("Right", RIGHT)):
        for prefix in ("", "Round", "Semiround"):
            action = "Striking" + prefix + side + "Sword"
            for i, pose in enumerate(poses[:6] if not prefix else poses):
                add(action, i + int(bool(prefix)), pose)
    for i, pose in EXECUTE.items():
        add("ExecutingSword", i, pose)
    for i, pose in DRAW.items():
        add("TransitionRaisingSword", i, pose)
        add("ExecutingSword", 21 + i, pose)
    for i, pose in QUICK.items():
        add("StrikingLeftSmalltalk", i, pose)
    for i, (right, left) in enumerate(EAT):
        add("Eating", i, (0, 0, 0, right, left))
    add("DroppingAle", 2, (0, 0, 0, [1, 30, 10], [7, 33, 9]))
    add("DroppingAle", 3, (0, 0, 0, [1, 32, 13], [8, 34, 11]))
    idx = np.array(sorted(rows))
    return (
        idx,
        np.array([rows[i][:3] for i in idx]),
        np.array([rows[i][3:] for i in idx]),
    )

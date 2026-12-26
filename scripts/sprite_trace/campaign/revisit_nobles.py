"""Reconstruct the running draw and crouched recovery at sprite scale."""

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from repair_mounted import _dimensions, _hand, _put, blade

# Height at the pelvis, forward bend, shoulder yaw and right/left ankle
# landmarks (height, forward distance) measured in the running draw.
_CHARGE = [
    (29, 0.45, -0.75, (5, 11), (13, -15)),
    (30, 0.4, -0.92, (5, 4), (12, -4)),
    (28, 0.47, -0.6, (5, -8), (12, 9)),
    (30, 0.45, -0.23, (14, -14), (6, 15)),
    (26, 0.78, 0.28, (12, -12), (6, 11)),
    (26, 0.78, 0.28, (12, -12), (6, 11)),
    (25, 0.69, 0.35, (8, 9), (6, -4)),
    (26, 0.61, 0.42, (5, 11), (6, 0)),
    (28, 0.47, 0.56, (5, 9), (5, -7)),
    (29, 0.27, 0.68, (5, 11), (5, -10)),
]


def _body(a, t, k, bind, px, pose):
    y, pitch, yaw, right, left = pose

    def rest(n):
        return Rotation.from_quat(
            a.nodes[a.names[n]].rotation or [0, 0, 0, 1]
        ).as_matrix()

    def put(n, r):
        t[n, "rotation"][k] = Rotation.from_matrix(r).as_quat()

    t["Hips", "translation"][k] = np.array([0, y, 0]) * 100 / px
    put("Hips", rest("Hips"))
    for n in ("Spine", "Spine01", "LeftShoulder", "RightShoulder", "Head", "neck"):
        put(n, rest(n))
    put(
        "Spine02", Rotation.from_euler("yx", [yaw, pitch]).as_matrix() @ rest("Spine02")
    )
    put(
        "neck",
        Rotation.from_euler("yx", [-yaw * 0.55, -pitch * 0.53]).as_matrix()
        @ rest("neck"),
    )
    for side, (up, z) in (("Right", right), ("Left", left)):
        thigh, shin, foot = [a.names[side + x] for x in ("UpLeg", "Leg", "Foot")]
        hip = bind[a.names["Hips"]]
        upper = bind[shin, :3, 3] - bind[thigh, :3, 3]
        lower = bind[foot, :3, 3] - bind[shin, :3, 3]
        offset = (bind[thigh, :3, 3] - hip[:3, 3]) * px
        d = np.array([-6 if side == "Right" else 6, up - y, z]) - offset
        axis = unit(d)
        pole = np.array([-0.14 if side == "Right" else 0.14, 0, 1])
        bend = unit(pole - axis * (axis @ pole))
        l1, l2 = np.linalg.norm(upper) * px, np.linalg.norm(lower) * px
        reach = min(l1 + l2 - 0.05, np.linalg.norm(d))
        along = (l1 * l1 - l2 * l2 + reach * reach) / (2 * reach)
        knee = axis * along + bend * np.sqrt(max(0, l1 * l1 - along * along))
        u = align(upper, knee) @ bind[thigh, :3, :3]
        v = align(lower, axis * reach - knee) @ bind[shin, :3, :3]
        put(side + "UpLeg", np.linalg.solve(hip[:3, :3], u))
        put(side + "Leg", np.linalg.solve(u, v))
        put(
            side + "Foot",
            np.linalg.solve(
                v,
                Rotation.from_euler("x", 0.72 if up > 9 and z < 0 else 0).as_matrix()
                @ bind[foot, :3, :3],
            ),
        )
    return a.transforms({key: v[k] for key, v in t.items()})


def repair(bank, action, actor, tracks):
    if bank not in ("Guisbourne", "Sherif", "sherif") or action not in (
        "TransitionCharging",
        "WakingUp",
        "ExecutingSword",
    ):
        return
    bind, H, px = _dimensions(actor, bank)
    for k in range(len(tracks["Sword", "rotation"]) - 1):
        wake = action == "WakingUp"
        execute = action == "ExecutingSword"
        guis = bank == "Guisbourne"
        if execute:
            # The two strikes have a different windup. Anchor the feet until impact.
            if guis:
                pitch = [0.27, 0.05, -0.28, -0.48, 0.46, 1.14, 1.14, 0.86, 0.27][k]
                yaw = [0.68, 0.22, 0.0, 0.0, 0.0, 0.18, 0.18, 0.4, 0.68][k]
                y = 24 if 5 <= k <= 7 else 29
            else:
                pitch = [
                    0.27,
                    0.10,
                    0.03,
                    0.0,
                    0.0,
                    0.08,
                    0.85,
                    0.85,
                    0.69,
                    0.66,
                    0.47,
                    0.27,
                ][k]
                yaw = [
                    0.68,
                    0.42,
                    0.76,
                    1.58,
                    1.77,
                    1.39,
                    0.1,
                    0.1,
                    -0.4,
                    -0.54,
                    -0.22,
                    0.68,
                ][k]
                y = 26 if 5 <= k <= 10 else 29
            pose = (y, pitch, yaw, (5, 11), (5, -10))
        elif wake:
            mid = k not in (0, 5)
            pose = (25 if mid else 27, 1.46 if mid else 0.96, 0.78, (5, 2), (5, -1))
        else:
            pose = _CHARGE[k]
        m = _body(actor, tracks, k, bind, px, pose)

        def hand(side, p, m=m, k=k):
            return _hand(actor, bind, m, H, tracks, k, side, np.asarray(p) / px) * px

        belt = np.array([7, pose[0] + 1, 1])
        out = unit(
            np.array(
                [
                    -0.04,
                    0.08 if wake and mid else (1.1 if execute or k >= 7 else 0.44),
                    1.0,
                ]
            )
        )
        _put(tracks, k, "Scabbard", belt / px, align([0, 1, 0], out))
        if execute:
            if k in (0, len(tracks["Sword", "rotation"]) - 2):
                row = blade(bank, "TransitionCharging", 9)
            elif guis and k == 3:
                row = np.array([0, 49, -16, 0, 38, -35])
            elif not guis and k == 5:
                row = np.array([11, 23, -3, 28, 8, -4])
            else:
                row = blade(bank, action, k)
            axis = unit(row[3:6] - row[:3])
            grip = hand("Right", row[:3] - 4 * axis)
            aim = unit(0.25 * axis + 0.75 * unit(row[3:6] - grip))
            if (guis and 2 <= k <= 6) or (not guis and 1 <= k <= 7):
                hand("Left", grip - 3 * aim)
            else:
                hand("Left", [13, y - 1, 4])
        elif wake:
            hand("Right", [-6, [17, 7, 10, 7, 10, 17][k], [20, 26, 23, 26, 23, 20][k]])
            hand("Left", [11, 27, -4])
            grip = belt + 2 * out
            aim = -out
        else:
            hand("Left", belt if k <= 4 else [13, pose[0] + 4, -6])
            if k < 2:
                grip = belt + 2 * out
                hand("Right", grip)
                aim = -out
            elif k < 4:
                grip = hand("Right", [5, 39, 16] if k == 2 else [7, 48, 23])
                aim = unit(belt - grip)
            else:
                row = blade(bank, action, k)
                axis = unit(row[3:6] - row[:3])
                grip = hand("Right", row[:3] - 4 * axis)
                aim = unit(row[3:6] - grip)
        _put(tracks, k, "Sword", grip / px, align([0, 1, 0], aim))

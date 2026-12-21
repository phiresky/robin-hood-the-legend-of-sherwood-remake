"""Robin's climbs, vaults, landings and shoulder-assisted jumps."""

import itertools

from common import J, align, bind, idle, mix, np, rotate, sides
from crouch import body, drop, kneel, leg


# Angles measured forward from vertically down. Arms and legs are listed
# left first. Positive lateral spread opens the elbows or knees.
def limb(R, side, parts, angles, h):
    for i, (b, c) in enumerate(itertools.pairwise(parts)):
        angle = angles[i]
        lateral = angles[2 + i] if len(angles) > 2 + i else (0.19 if not i else -0.04)
        R[J[side + b]] = rotate("x", -angle) @ align(
            bind[J[side + c]] - bind[J[side + b]], np.array([h * lateral, -1.0, 0.0])
        )
    if parts[0] == "Arm":
        R[J[side + "Hand"]] = R[J[side + "ForeArm"]]


def reach(p, L, R):
    for side, h, arm in [("Left", 1, L), ("Right", -1, R)]:
        limb(p[0], side, ("Arm", "ForeArm", "Hand"), arm, h)
    return p


def air(y, z, bend, turn, L, R, l, r, roll=0):
    p = body(y, z, bend, turn, roll)
    for side, h, angles in [("Left", 1, L), ("Right", -1, R)]:
        thigh, calf, pitch, *spread = angles
        limb(p[0], side, ("UpLeg", "Leg", "Foot"), (thigh, calf, *spread), h)
        p[0][J[side + "Foot"]] = p[0][J[side + "ToeBase"]] = rotate(
            "y", h * 6
        ) @ rotate("x", pitch)
    return reach(p, l, r)


def climb(f, ladder):
    # The upper hand is opposite the knee being raised. The wall stride
    # swings wider and the trunk leans away during the pull.
    phase = np.cos(f * np.pi / 6)
    if ladder:
        height = [
            0.46,
            0.48,
            0.50,
            0.50,
            0.50,
            0.53,
            0.49,
            0.48,
            0.47,
            0.46,
            0.46,
            0.46,
        ][f]
        p = body(height, -0.14, 22 - 4 * phase, 8 * phase, -4 * phase)
    else:
        height = [
            0.55,
            0.56,
            0.56,
            0.56,
            0.60,
            0.63,
            0.66,
            0.56,
            0.56,
            0.56,
            0.54,
            0.53,
        ][f]
        p = body(height, -0.167, -10 - 5 * phase, 12 * phase, -5 * phase)
    R = p[0]
    for side, h, offset in sides:
        k = (f + (0 if h == 1 else 6)) % 12
        if ladder:
            thigh = [85, 71, 55, 42, 33, 26, 22, 23, 35, 54, 76, 88][k]
            shin = [-11, -12, -12, -10, -7, -4, -1, -5, -19, -25, -23, -16][k]
            upper = [82, 99, 113, 125, 133, 132, 126, 116, 100, 84, 66, 61][k]
            lower = [131, 128, 125, 123, 122, 121, 119, 118, 116, 123, 134, 135][k]
            spread = 0.14
        else:
            thigh = [107, 98, 80, 54, 35, 24, 17, 29, 53, 75, 90, 103][k]
            shin = [-12, -10, -8, -4, 4, 11, 13, 6, -3, -9, -14, -13][k]
            upper = [35, 40, 59, 86, 111, 128, 139, 130, 103, 75, 59, 41][k]
            lower = [116, 127, 140, 151, 154, 155, 148, 140, 127, 120, 112, 111][k]
            spread = 0.34 + 0.31 * (thigh / 105) ** 2
        limb(
            R, side, ("UpLeg", "Leg", "Foot"), (thigh, shin, spread, -spread * 0.45), h
        )
        R[J[side + "Foot"]] = R[J[side + "ToeBase"]] = rotate(
            "x", max(0, 20 - thigh * 0.22)
        )
        limb(R, side, ("Arm", "ForeArm", "Hand"), (upper, lower, 0.28, -0.20), h)
    return p


def ledge(f):
    # The placement anchor moves to the upper plane at frame four.
    if f == 8:
        return kneel()
    return air(
        *[
            (0.81, -0.135, 5, 0, (18, 1, 43), (13, -7, 51), (148, 165), (140, 160)),
            (0.85, -0.216, 15, 4, (90, -9, 24), (80, -7, 27), (130, 145), (111, 137)),
            (1.04, -0.17, 12, 1, (47, -2, 44), (23, -17, 50), (66, 105), (57, 96)),
            (1.26, -0.138, 14, -3, (56, 0, 9), (22, -10, 11), (18, 73), (15, 70)),
            (
                -0.01,
                -0.19,
                34,
                -8,
                (120, -21, 0, 0.79, -0.12),
                (25, -7, 9),
                (14, 64),
                (-3, 48),
            ),
            (
                0.09,
                -0.156,
                42,
                -7,
                (119, -13, -4, 0.64, -0.14),
                (41, -28, 28),
                (2, 57),
                (-6, 41),
            ),
            (
                0.16,
                -0.116,
                52,
                -7,
                (113, -5, 0, 0.42, -0.19),
                (34, -45, 52),
                (-3, 43),
                (-15, 20),
            ),
            (
                0.21,
                -0.022,
                60,
                8,
                (100, -9, 0, 0.32, -0.19),
                (10, -82, 68),
                (-10, 52),
                (-12, 10),
            ),
        ][f]
    )


def launch(f):
    y, z, lean = [(0.461, -0.035, 19), (0.376, -0.07, 36), (0.481, -0.042, 8)][f]
    p = body(y, z, lean, 2)
    for side, h, _ in sides:
        leg(*p, side, h, 0.03 * h, 0, width=0.095)
    arm = [(-24, 5), (-67, -36), (67, 123)][f]
    return reach(p, arm, arm)


def long_jump(f):
    return air(
        *[
            (0.555, 0.006, 18, -15, (-35, -29, 46), (74, -18, 1), (57, 90), (-47, -15)),
            (0.58, -0.008, 28, -20, (-39, -58, 51), (79, 2, 1), (86, 97), (-52, -21)),
            (
                0.62,
                -0.017,
                34,
                -26,
                (-35, -66, 57),
                (69, 44, -12),
                (100, 104),
                (-65, -45),
            ),
            (0.53, 0.006, 41, -21, (-2, -72, 54), (61, 56, -17), (85, 94), (-18, 10)),
            (0.451, -0.188, 37, -12, (42, -57, 37), (50, 40, -10), (58, 81), (-24, 15)),
        ][f]
    )


def assisted(f):
    if f == 5:
        return body(1.515, -0.057, 6, 3)
    return air(
        *[
            (0.55, -0.473, 10, 3, (29, -28, 24), (96, -18, 2), (39, 81), (25, 91)),
            (0.666, -0.47, 12, 4, (17, -8, 26), (111, -14, 0), (83, 92), (47, 94)),
            (0.92, -0.41, 38, 10, (-7, -39, 45), (93, -7, 0), (12, 57), (8, 76)),
            (0.971, -0.336, 44, 12, (51, -17, 15), (104, -9, 0), (-9, 33), (3, 62)),
            (1.363, -0.141, 27, 5, (50, -32, 7), (53, -29, 4), (30, 70), (33, 73)),
        ][f]
    )


def pose(index, frame, count):
    i = index
    f = frame
    if i in (27, 30, 42, 45):
        k = 11 - f if i in (30, 45) else f
        # The down-ladder cycle exchanges rung contacts one frame earlier.
        if i == 45 and f in (5, 6):
            k = f
        p = climb(k, i >= 42)
    elif i in (26, 28, 32, 41, 43):
        if i == 43 and f == 5:
            p = climb(0, True)
        else:
            p = ledge(8 - f if i in (28, 43) else f + 4 if i == 41 else f)
    elif i in (25, 29, 40, 44):
        k = 2 - f if i == 29 else 1 - f if i == 44 else f
        if i == 29 and f == 2:
            p = idle()
        else:
            p = body(0.546 if i < 40 else 0.49, -0.01, -7 if i < 40 else 6, 4)
            leg(*p, "Right", -1, -0.016, 0, width=0.068)
            leg(*p, "Left", 1, 0.132, 13, 0.29 if k == 1 else 0.131, width=0.109)
            p = reach(p, (7, 103 if k else 73), (48, 119) if k else (12, 63))
    elif i == 31:
        p = launch(f)
    elif i == 33:
        p = air(
            0.63, -0.102, -11, 0, (-3, -23, 54), (-5, -28, 52), (157, 177), (154, 175)
        )
    elif i == 34:
        if f == 0:
            p = kneel()
        elif f == 1:
            p = mix(kneel(), drop(3), 0.25)
        elif f == 2:
            p = air(0.23, 0.17, 69, 21, (109, 12, 4), (61, -15, 21), (-11, 46), (4, 29))
        elif f == 3:
            p = air(
                0.77,
                -0.06,
                22,
                29,
                (105, -21, 28),
                (4, -3, 44),
                (111, 105),
                (-26, 5, 0.9, 0.61),
            )
        else:
            p = air(
                0.65,
                -0.026,
                8,
                7,
                (81, -20, 32),
                (8, -8, 43),
                (132, 148),
                (44, 61, 1.3, 1.1),
            )
    elif i == 35:
        p = [drop(2), drop(3), kneel()][f]
    elif i == 36:
        p = air(
            0.634, 0.157, -14, 6, (58, -18, 45), (14, -14, 54), (157, 166), (122, 156)
        )
    elif i == 37:
        p = launch(f)
    elif i == 38:
        if f == 0:
            p = air(0.432, -0.106, 30, -5, (65, -32, 0), (63, 4, 0), (16, 61), (-8, 8))
        elif f == 1:
            p = reach(launch(1), (-7, 16), (-4, 12))
        else:
            p = [kneel(), drop(3), drop(2), drop(1), drop(0)][f - 2]
    elif i == 39:
        p = long_jump(f)
    elif i in (125, 126):
        p = assisted(f if i == 125 else max(0, 5 - f))
    elif i == 127:
        p = assisted(5)
        p[1][1] += [0, 0.014, -0.01, -0.025, -0.014, -0.027, -0.014, -0.019][f]
    elif i in (128, 129):
        if f == 0:
            p = assisted(5)
        else:
            p = launch(min(2, f - 1) if i == 128 else min(1, f - 1))
            p[1][:] += [0, 0.965, -0.035]
    else:
        raise ValueError(index)
    return *p, "none"

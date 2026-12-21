"""Robin's interactions, in the order of the directional sprite rows."""

from common import J, a, bind, fk, idle, norm, np, rotate, sides, unit
from crouch import arm, body, drop, kneel, leg
from fall import _arms, _legs, _torso


def grounded(R, r):
    r[1] -= (a.skin(fk(R, r))[:, 1].min() - a.origin[1]) / a.height
    return R, r


def lift(i, f):
    # Both carriers reverse the same sequence on release. The peasant carries
    # Robin crosswise, with the head extending out on the carrier's left.
    short = i in (117, 118, 138)
    f = {116: 4, 118: 2, 137: 4 - f, 138: 2 - f}.get(i, f)
    if short:
        f = (2, 3, 4)[f]
    R, r = idle()
    height, hip, chest, head, thigh, calf, foot, upper, lower = [
        (0.12, -87, -89, -72, -102, -81, -74, -95, -129),
        (0.326, -46, -43, -21, -81, -31, -17, -103, -137),
        (0.522, 16, 38, 53, -29, 25, 26, -67, -98),
        (0.733, 45, 68, 99, 10, 49, 56, -17, -33),
        (0.914, 76, 122, 148, 34, 64, 69, 9, -7),
    ][f]
    r[:] = 0, height - (0.053 if short else 0), 0
    _torso(R, hip, chest, head)
    _legs(R, (thigh, calf, foot, 0.19), (thigh - 8, calf + 4, foot + 2, 0.28))
    _arms(R, (upper, lower, 0.36, 0.13), (upper - 7, lower - 4, 0.39, 0.2))
    if short:
        R = rotate("y", 90) @ R
    return grounded(R, r) if f == 0 else (R, r)


def take(i, f, n):
    if i in (119, 123):
        if min(f, n - 1 - f) < 4:
            return drop(min(f, n - 1 - f))
        f -= 4
    if i in (119, 141):
        t = [0, 0.85, 0.39, 1, 0.62, 0][f]
        R, r = kneel(t, 3 * t)
        arm(
            R,
            "Right",
            [-0.34, -1, -0.28 + 0.5 * t],
            [0.64 - 0.68 * t, -1, 0.27 + 0.17 * t],
        )
        return R, r
    t = ([0, 1, 0] if i == 123 else [0, 0.5, 1, 0.48, 0])[f]
    return kneel(t, 5 * t)


def twist_pose(lean, twist, dip=0, advance=0, stride=0.075, heel=0):
    R, r = body(0.545 - dip, advance, lean, twist)
    leg(R, r, "Right", -1, -stride, heel)
    leg(R, r, "Left", 1, stride, 0)
    return R, r


def hit(f):
    spring = [0, 0.35, 0.76, 1, 0, 0, 0.12, 0][f]
    reach = [0, 0, 0, 0, 1, 1, 0.34, 0][f]
    R, r = twist_pose(
        6 + 22 * reach,
        -42 * spring + 43 * reach,
        0.061 * spring + 0.087 * reach,
        0.076 * reach - 0.042 * spring,
        0.087 + 0.088 * reach,
        42 * reach,
    )
    arm(
        R,
        "Right",
        [-0.54 + 0.62 * reach, -1 + 1.04 * reach, -0.72 * spring + reach],
        [0.76 - 0.53 * reach, 0.07 + 0.43 * spring - 0.16 * reach, 1],
    )
    arm(
        R,
        "Left",
        [0.47, -1, 0.53 * spring - 0.86 * reach],
        [-0.44, 0.45 - 0.95 * reach, 1],
    )
    return R, r


def give(i, f):
    # A toss passes through an upswing. Payment is held out palm first.
    low = (-0.28, -1, -0.11), (0.14, -1, 0.26)
    belt = (-0.41, -1, 0.02), (0.9, -0.08, 0.76)
    if i == 121:
        upper, lower, yaw = [
            (*low, 0),
            ((-0.34, -1, -0.59), (0.14, -1, 0.31), -11),
            (*belt, -16),
            ((-0.35, -0.65, 1), (0.29, 0.92, 0.44), 4),
            ((-0.18, -0.21, 1), (0.36, 0.09, 1), 19),
            ((-0.1, -0.46, 1), (0.24, -0.24, 1), 23),
        ][f]
    else:
        upper, lower, yaw = [
            (*low, 0),
            (*belt, -7),
            (*belt, -9),
            ((-0.1, -0.6, 1), (0.32, 0.08, 1), 11),
            ((-0.1, -0.6, 1), (0.32, 0.08, 1), 11),
            ((-0.26, -1, 0.35), (0.22, -0.67, 1), 6),
            (*low, 0),
        ][f]
    R, r = twist_pose(4 + 0.24 * yaw, yaw)
    arm(R, "Right", upper, lower)
    arm(R, "Left", [0.26, -1, -0.19 - 0.018 * yaw], [-0.07, -1, 0.38])
    return R, r


def tumble(f):
    R, r = idle()
    # The legs fold toward the chest while the back rolls across the floor.
    turn = [-69, -151, -238, -321][f]
    _torso(R, 0, 38, 78)
    _legs(R, (-132, -5, -3, 0.39), (-138, -8, -7, 0.44))
    _arms(R, (-42, -134, 0.71, 0.24), (-49, -142, 0.66, 0.23))
    return grounded(rotate("x", turn) @ R, r)


def wriggle(f):
    R, r = idle()
    t = [0, 1, 0, -1][f]
    _torso(R, -84, -85, -65 + 8 * t, 15 * t, -27 * t)
    _legs(
        R,
        (-126 - 22 * t, -56 + 17 * t, -62, 0.27),
        (-126 + 22 * t, -56 - 17 * t, -58, 0.33),
    )
    _arms(
        R,
        (-104 - 40 * t, -157 - 23 * t, 0.77, 0.5),
        (-104 + 40 * t, -157 + 23 * t, 0.74, 0.45),
    )
    return grounded(R, r)


def cloak(f):
    R, r = twist_pose([5, 8, 11, 6, 3][f], [0, -9, 4, 8, 0][f])
    right = [
        ((-0.32, -1, 0.4), (0.77, 1, 0.31)),
        ((-0.85, -0.44, 0.41), (0.84, 1, 0.24)),
        ((-1, 0.17, 0.22), (0.64, 1, -0.49)),
        ((-1, -0.33, -0.19), (-0.95, -0.57, 0.14)),
        ((-0.27, -1, -0.07), (0.01, -1, 0.29)),
    ][f]
    arm(R, "Right", *right)
    if f:
        arm(R, "Left", *[(-x, y, z) for x, y, z in right])
    return R, r


def target(f):
    forward = [0, 0.54, 1, 0.81, 0.65, 0.38, 0][f]
    pull = [0, 0, 0, 0.59, 1, 0.52, 0][f]
    R, r = twist_pose(4 + 15 * forward, -35 * pull, 0.028 * forward, 0.023 * forward)
    for side, h, _ in sides:
        arm(
            R,
            side,
            [0.28 * h - 0.52 * pull, -1 + 0.91 * forward, forward - 0.59 * pull],
            [
                -0.24 * h - 0.89 * pull,
                -1 + 1.03 * forward - 0.24 * pull,
                0.28 + forward,
            ],
        )
    return R, r


def pole(f):
    f = [0, 1, 2, 3, 3, 1, 0][f]
    R, r = twist_pose(
        [5, -7, 11, 31][f],
        [-42, -37, -16, -7][f],
        [0.04, 0.05, 0.058, 0.099][f],
        [0, -0.013, 0.018, 0.065][f],
        0.151,
        [0, 0, 11, 34][f],
    )
    # Solve both hands on the same line so the shaft stays inside the grips.
    back, axis, spacing, tip = [
        ([-0.16, 0.676, -0.242], [0.53, -0.075, 1], 0.47, 0.96),
        ([0.109, 0.857, -0.074], [-0.13, -0.29, 1], 0.301, 0.926),
        ([0.136, 0.776, 0.008], [-0.13, -0.29, 1], 0.304, 0.936),
        ([0.157, 0.683, 0.064], [-0.16, -0.36, 1], 0.313, 0.936),
    ][f]
    axis = unit(np.array(axis))
    pts = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    for side, h, _ in sides:
        shoulder, elbow, wrist = [J[side + n] for n in ("Arm", "ForeArm", "Hand")]
        target = np.array(back) + (spacing if h == 1 else 0) * axis
        d = target - pts[shoulder]
        pole = np.array([h, -1 if h > 0 else -0.42, -0.75])
        u = norm(bind[elbow] - bind[shoulder])
        v = norm(bind[wrist] - bind[elbow]) + 0.032
        projection = (d @ d + u * u - v * v) / (2 * norm(d))
        upper = unit(d) * projection + unit(
            pole - unit(d) * (pole @ unit(d))
        ) * np.sqrt(max(0, u * u - projection**2))
        arm(R, side, upper, d - upper)
    return R, r, ("staff", axis, tip)


def plunge(f):
    R, r = idle()
    r[1] = [0.548, 0.583, 0.594, 0.572, 0.564][f]
    _torso(R, 5, [18, 12, -7, -13, 0][f], -12, 9)
    _legs(
        R,
        [
            (-41, 9, 1, 0.17),
            (-69, -8, 15, 0.24),
            (-42, 14, 21, 0.29),
            (-24, 5, 17, 0.22),
            (-4, 1, 15, 0.16),
        ][f],
        [
            (11, 57, 51, 0.1),
            (26, 74, 63, 0.18),
            (19, 54, 49, 0.24),
            (3, 19, 21, 0.26),
            (2, 5, 13, 0.16),
        ][f],
    )
    _arms(
        R,
        [
            (19, -52, 0.33, 0.13),
            (-21, -98, 0.84, 0.17),
            (-92, -142, 1, 0.49),
            (-132, -164, 1, 0.12),
            (-156, -174, 0.63, 0.1),
        ][f],
        [
            (-72, -127, 0.34, 0.27),
            (-62, -116, 0.64, 0.41),
            (-86, -143, 1, 0.26),
            (-118, -147, 1, 0.13),
            (-142, -162, 0.64, 0.14),
        ][f],
    )
    return R, r


def pose(index, frame, count):
    i, f = index, frame
    gear = "none"
    if i in (115, 116, 117, 118, 137, 138):
        p = lift(i, f)
    elif i in (119, 123, 140, 141):
        p = take(i, f, count)
    elif i == 120:
        p = hit(f)
    elif i in (121, 122):
        p = give(i, f)
    elif i == 124:
        p = tumble(f)
    elif i == 130:
        p = wriggle(f)
    elif i in (131, 132):
        p = cloak(f)
        if f <= 1:
            gear = "cape"
    elif i in (133, 134):
        if f == 0:
            R, r = kneel(1)
            _torso(R, 56, 112, 147)
            _arms(R, (-18, -31, 0.71, 0.56))
            p = grounded(R, r)
            if i == 133:
                gear = "leaves"
        else:
            p = drop(4 - f)
    elif i == 135:
        p = target(f)
    elif i == 136:
        return pole(f)
    elif i == 139:
        p = plunge(f)
    else:
        raise ValueError(i)
    return *p, gear

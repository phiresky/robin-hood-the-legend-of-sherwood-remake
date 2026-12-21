"""Impact reactions and recoveries in the actor's local frame."""

from common import J, a, align, bind, fk, idle, np, rotate, unit
from crouch import kneel


def _torso(R, hip, chest, head, twist=0, glance=0):
    R[a.hip] = rotate("x", hip)
    for bone, fraction in [
        ("Spine02", 0.65),
        ("Spine01", 0.9),
        ("Spine", 1),
        ("LeftShoulder", 1),
        ("RightShoulder", 1),
    ]:
        R[J[bone]] = rotate("x", hip + (chest - hip) * fraction) @ rotate(
            "y", twist * fraction
        )
    for bone in ("neck", "Head", "head_end", "headfront"):
        R[J[bone]] = rotate("x", head) @ rotate("y", glance)


def _segment(R, side, b, c, pitch, spread):
    # Align in the sagittal plane first so the roll stays continuous upside down.
    i, j = J[side + b], J[side + c]
    R[i] = rotate("x", pitch) @ align(bind[j] - bind[i], [spread, -1, 0])


def _arms(R, right, left=None):
    for side, h, angles in [("Right", -1, right), ("Left", 1, left or right)]:
        upper, lower, out, inward = angles
        _segment(R, side, "Arm", "ForeArm", upper, h * out)
        _segment(R, side, "ForeArm", "Hand", lower, -h * inward)
        R[J[side + "Hand"]] = R[J[side + "ForeArm"]]


def _legs(R, right, left=None):
    for side, h, angles in [("Right", -1, right), ("Left", 1, left or right)]:
        thigh, shin, foot, spread = angles
        _segment(R, side, "UpLeg", "Leg", thigh, h * spread)
        _segment(R, side, "Leg", "Foot", shin, h * spread * 0.65)
        R[J[side + "Foot"]] = R[J[side + "ToeBase"]] = rotate("x", foot) @ rotate(
            "y", h * 11
        )


def _extract(f, stance):
    R, r = kneel() if stance == "low" else idle()
    z = {"low": -0.018, "staff": -0.032, "bow": -0.02, "free": 0}[stance]
    r[2] = z
    if stance == "bow":
        _legs(R, (-31, -11, 0, 0.12), (11, 32, 14, 0.12))
    elif stance == "staff":
        _legs(R, (-21, -3, 0, 0.15), (4, 24, 7, 0.13))
    elif stance == "free":
        _legs(R, (0, 10, 0, 0.14), (-12, 1, 0, 0.11))
    if f < 0 or (stance == "low" and f == 9):
        return R, r
    # Recoil, twist, reach across the chest, pull, release.
    recoil = [20, 32, 35, 32, 20, 2, -1, -1, 1, 0][f]
    twist = [3, -48, -65, -48, 3, 13, 16, 15, 7, 0][f]
    if stance == "low":
        _torso(R, 12, 25 - recoil, 7 - recoil * 0.5, twist, twist * 0.5)
    else:
        _torso(R, -recoil * 0.35, 5 - recoil, 3 - recoil * 0.8, twist, twist * 0.5)
    right = [
        (5, -12, 0.34, 0.12),
        (24, 3, 0.9, 0.16),
        (32, -20, 1.3, -0.48),
        (24, 3, 0.9, 0.16),
        (5, -12, 0.34, 0.12),
        (-24, -155, 0.23, 1.35),
        (-44, -137, 0.13, 0.61),
        (-49, -121, 0.19, 0.3),
        (-33, -83, 0.18, 0.12),
        (5, -20, 0.23, 0),
    ]
    left = [
        (8, -27, 0.37, -0.24),
        (17, -12, 0.65, -0.29),
        (15, -51, 0.82, -0.5),
        (17, -12, 0.65, -0.29),
        (8, -27, 0.37, -0.24),
    ]
    off = left[f] if f < 5 else (8, -19, 0.23, 0.09)
    if stance in ("staff", "bow"):
        off = (-12, -71, 0.47, 0.23) if f < 5 else (-5, -49, 0.34, 0.2)
    _arms(R, right[f], off)
    return R, r


def _forward(f):
    R, r = idle()
    hip, chest, head, z = [
        (15, 35, 66, -0.018),
        (19, 34, 72, -0.019),
        (21, 42, 71, -0.033),
        (16, 26, 51, -0.018),
        (24, 33, 45, -0.009),
        (49, 53, 56, 0.002),
        (74, 75, 60, 0.014),
        (88, 89, 87, 0.014),
    ][f]
    r[2] = z
    _torso(R, hip, chest, head, 0, [0, 3, 6, 6, 9, 15, 31, 53][f])
    right = [
        (-19, 22, 0, 0.14),
        (-33, 58, 40, 0.18),
        (-10, 90, 81, 0.16),
        (9, 96, 98, 0.19),
        (25, 99, 105, 0.24),
        (53, 99, 125, 0.31),
        (80, 98, 152, 0.39),
        (88, 92, 162, 0.42),
    ]
    left = [
        (-13, 15, 0, 0.13),
        (-24, 43, 22, 0.15),
        (-5, 87, 82, 0.12),
        (6, 93, 96, 0.1),
        (20, 97, 102, 0.14),
        (45, 97, 116, 0.21),
        (74, 95, 147, 0.18),
        (83, 96, 159, 0.18),
    ]
    _legs(R, right[f], left[f])
    # Both hands clutch the abdomen, then the elbows break the fall.
    _arms(
        R,
        [
            (37, -116, 0.41, 1.2),
            (37, -119, 0.41, 1.1),
            (43, -120, 0.38, 1.1),
            (29, -125, 0.41, 1),
            (32, -118, 0.37, 1),
            (46, -100, 0.39, 0.91),
            (64, -79, 0.43, 0.98),
            (81, -83, 0.33, 0.79),
        ][f],
    )
    return R, r


def _back(f):
    R, r = idle()
    hip, chest, head, z = [
        (11, 23, 48, -0.012),
        (-2, -6, 9, -0.009),
        (-20, -26, -3, -0.031),
        (-39, -43, -21, -0.055),
        (-62, -66, -44, -0.047),
        (-81, -80, -68, -0.025),
        (-89, -88, -86, -0.012),
        (-89, -89, -91, -0.012),
    ][f]
    _torso(R, hip, chest, head, 0, [0, -3, 0, 3, 8, 7, 4, 26][f])
    r[2] = z
    right = [
        (-12, 13, 0, 0.16),
        (-18, 10, 0, 0.19),
        (-34, 3, 0, 0.19),
        (-55, -15, -9, 0.19),
        (-93, -56, -46, 0.18),
        (-105, -68, -56, 0.17),
        (-105, -72, -66, 0.15),
        (-93, -85, -82, 0.18),
    ]
    left = [
        (-10, 14, 0, 0.18),
        (-58, 17, 0, 0.13),
        (-74, -51, -53, 0.17),
        (-110, -48, -46, 0.25),
        (-131, -65, -52, 0.32),
        (-119, -63, -56, 0.3),
        (-122, -59, -61, 0.3),
        (-94, -86, -85, 0.13),
    ]
    _legs(R, right[f], left[f])
    right_arm = [
        (24, -16, 0.34, -0.32),
        (-33, -83, 0.33, 0.13),
        (-73, -156, 0.34, 0.29),
        (-93, -146, 0.43, 0.41),
        (-121, -163, 0.43, 0.36),
        (-99, -196, 0.47, 0.4),
        (-78, -124, 0.4, 0.4),
        (-83, -102, 0.45, 0.21),
    ]
    left_arm = [
        (4, -17, 0.26, 0.04),
        (-15, -56, 0.28, 0.11),
        (-106, -178, 0.35, 0.23),
        (-96, -164, 0.27, 0.39),
        (-110, -132, 0.28, 0.15),
        (-98, -110, 0.33, 0.08),
        (-83, -99, 0.25, 0.13),
        (-85, -90, 0.29, -0.23),
    ]
    _arms(R, right_arm[f], left_arm[f])
    return R, r


def _rise(f):
    if f == 0:
        return _back(6)
    R, r = idle()
    # Rock onto shoulders, extend the legs over the hips, kick through an
    # arch, then absorb the landing in a deep squat.
    hip, chest, head, z = [
        (-116, -104, -68, -0.011),
        (-141, -117, -71, -0.023),
        (-155, -129, -81, -0.041),
        (-137, -115, -82, -0.012),
        (-72, -107, -123, 0.045),
        (18, -15, -8, 0.042),
        (18, 9, 14, 0.032),
        (7, 13, 8, 0.011),
        (1, 4, 1, 0),
    ][f - 1]
    r[2] = z
    _torso(R, hip, chest, head)
    legs = [
        (-217, -114, -121, 0.16),
        (-247, -148, -139, 0.16),
        (-218, -154, -143, 0.23),
        (-153, -113, -98, 0.27),
        (-90, -54, -54, 0.25),
        (-74, 63, 8, 0.34),
        (-69, 55, 4, 0.32),
        (-42, 30, 0, 0.21),
        (-12, 11, 0, 0.13),
    ]
    _legs(R, legs[f - 1])
    arms = [
        (-105, -220, 0.7, 0.74),
        (-146, -249, 0.76, 0.71),
        (-157, -260, 0.84, 0.64),
        (-188, -291, 0.8, 0.25),
        (-273, -322, 0.54, 0.27),
        (-160, -190, 0.7, 0.25),
        (-65, -112, 0.48, 0.16),
        (-21, -60, 0.36, 0.15),
        (7, -23, 0.27, 0.06),
    ]
    _arms(R, arms[f - 1])
    return R, r


def _gear(stance, kind, f):
    if stance == "staff":
        if kind == 0:
            v = [
                (0.9, 0.06, 0.55),
                (0.41, 0.21, 0.9),
                (0.24, 0.09, 1),
                (0.41, 0.21, 0.9),
                (0.9, 0.06, 0.55),
                (0.55, -0.26, 1),
                (0.63, -0.16, 1),
                (0.84, 0, 0.91),
                (0.98, 0.2, 0.44),
            ][f]
        elif kind == 1:
            if f >= 3:
                return "none"
            v = [(0.19, 1, 0.41), (0.13, 0.74, 0.9), (0, 0.22, 1)][f]
        elif kind in (3, 4, 5):
            v = [
                (0.16, 0.42, 1),
                (0.19, 1, -0.14),
                (0.21, 0.17, -1),
                (0.41, 0.81, -1),
                (0.62, 0.56, -1),
                (0.83, 0.33, -1),
                (0.86, 0.29, -1),
                (0.86, 0.29, -1),
            ][f]
        elif kind == 6:
            v = [
                (0.86, 0.29, -1),
                (0.8, 0.21, -1),
                (0.84, 0.24, -1),
                (0.87, 0.25, -1),
                (0.89, 0.11, -1),
                (0.83, 0.14, -1),
                (0.91, 0.42, -0.19),
                (0.95, 0.12, -0.75),
                (0.86, 0.49, -0.51),
                (0.98, 0.18, 0.52),
            ][f]
        else:
            return "none"
        return "staff", unit(np.array(v)), 0.58
    if stance == "bow":
        if kind == 0:
            v = [
                (-1, 0.35, -0.32),
                (-0.86, 0.24, -0.67),
                (-0.82, 0.21, -0.78),
                (-0.86, 0.24, -0.67),
                (-1, 0.35, -0.32),
                (-1, 0.13, -0.04),
                (-1, 0.03, 0.11),
                (-1, 0.05, 0.14),
                (-1, 0.07, -0.04),
                (-0.94, 0.37, -0.35),
            ][f]
        elif kind in (1, 2):
            v = (-1, 0.15 * (1 - f / 7), -0.06)
        elif kind in (3, 4, 5):
            v = [
                (-1, 0.33, -0.25),
                (-1, 0.12, 0.16),
                (-0.7, 0.14, 1),
                (-0.45, 0.22, -1),
                (-0.13, 0.14, -1),
                (-0.23, 0.04, -1),
                (-0.24, 0, -1),
                (-0.24, 0, -1),
            ][f]
        else:
            v = [
                (-0.24, 0, -1),
                (-0.07, 0.3, -1),
                (-0.11, 0.22, -1),
                (-0.2, 0.23, -1),
                (-0.21, 0.1, -1),
                (-0.35, 0.08, -1),
                (-0.45, 0.66, -1),
                (-0.73, 0.19, -0.6),
                (-1, 0.31, -0.42),
                (-0.94, 0.37, -0.35),
            ][f]
        return "bow", unit(np.array(v))
    return "none"


def pose(index, frame, count):
    if 46 <= index <= 52:
        stance, kind = "free", index - 46
    elif 53 <= index <= 55:
        stance, kind = "low", (0, 1, 3)[index - 53]
    elif 91 <= index <= 97:
        stance, kind = "staff", index - 91
    elif 108 <= index <= 114:
        stance, kind = "bow", index - 108
    else:
        raise ValueError(index)
    f = frame
    if kind == 0:
        R, r = _extract(f - int(stance == "low"), stance)
    elif kind in (1, 2):
        f = 7 if kind == 2 else (f + 2 if stance == "low" else f)
        R, r = _forward(f)
        if stance == "low" and f == 2:
            R, r = kneel()
            _torso(R, 29, 53, 71)
            _arms(R, (47, -117, 0.39, 1), (39, -102, 0.37, 1.1))
    elif kind in (3, 4, 5):
        if kind != 3:
            f = kind + 2
        R, r = _back(f)
        if stance == "low" and f == 0:
            R, r = kneel()
            _torso(R, 27, 42, 49)
        elif stance == "low" and f == 1:
            _legs(R, (-57, 68, 33, 0.19), (-77, 27, 1, 0.19))
            _torso(R, -8, -16, 5)
        elif stance == "low" and f == 2:
            _legs(R, (-61, 15, 0, 0.18), (-87, -35, -42, 0.25))
            _torso(R, -26, -35, -12)
    else:
        R, r = _rise(f)
    # Ground reference changes from feet to knees, hips and shoulders.
    r[1] -= (a.skin(fk(R, r))[:, 1].min() - a.origin[1]) / a.height
    return R, r, _gear(stance, kind, f)

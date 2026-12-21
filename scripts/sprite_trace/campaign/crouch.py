from common import J, aim, align, bind, feet, idle, norm, np, rotate, unit, walk


# Heights, forward offsets and swing clearances are fractions of standing height.
# Foot pitch rolls the boot onto the toe during kneeling and push-off.
def leg(R, root, side, h, z, pitch, lift=0, width=0.114, spread=0.14):
    hip, knee, ankle, toe = [J[side + n] for n in ("UpLeg", "Leg", "Foot", "ToeBase")]
    F = rotate("y", h * 6) @ rotate("x", pitch)
    R[ankle] = R[toe] = F
    start = root + R[J["Hips"]] @ (bind[hip] - bind[J["Hips"]])
    end = np.array([width * h, lift - (feet[side] @ F.T)[:, 1].min(), z])
    d = end - start
    axis = unit(d)
    pole = np.array([h * spread * np.hypot(d[1], d[2]), d[2], -d[1]])
    pole = unit(pole - axis * (axis @ pole))
    u, v = bind[knee] - bind[hip], bind[ankle] - bind[knee]
    projection = (d @ d + u @ u - v @ v) / (2 * norm(d))
    upper = axis * projection + pole * np.sqrt(max(0, u @ u - projection**2))
    R[hip] = align(u, upper)
    R[knee] = align(v, d - upper)


def body(y, z, tilt, twist, roll=0, x=0):
    R, root = idle()
    root[:] = x, y, z
    R[J["Hips"]] = rotate("y", -twist * 0.5) @ rotate("x", tilt * 0.59)
    for n, w in [
        ("Spine02", 0.98),
        ("Spine01", 1.0),
        ("Spine", 1.14),
        ("LeftShoulder", 1.14),
        ("RightShoulder", 1.14),
    ]:
        R[J[n]] = rotate("z", roll) @ rotate("x", tilt * w) @ rotate("y", twist * w)
    for n in ("Head", "neck", "head_end", "headfront"):
        R[J[n]] = rotate("y", twist * 0.25) @ rotate("x", tilt * 0.35)
    return R, root


def arm(R, side, upper, lower):
    aim(R, side + "Arm", side + "ForeArm", upper)
    aim(R, side + "ForeArm", side + "Hand", lower)
    R[J[side + "Hand"]] = R[J[side + "ForeArm"]]


def kneel(reach=0, breath=0):
    R, r = body(0.238, -0.016, 55 + breath, 9, 10)
    leg(R, r, "Right", -1, -0.145, 64, width=0.091, spread=0.26)
    leg(R, r, "Left", 1, 0.171, 0, width=0.12, spread=0.31)
    arm(R, "Right", [-0.36, -1, -0.12 + reach * 0.26], [0.05, -1, 0.19 + reach * 0.2])
    arm(R, "Left", [0.69, -1, -0.48], [0.22 - 0.68 * (1 - reach), -0.42, 0.89])
    return R, r


# Side-view keyframes in order from standing to the kneeling hold.
def drop(f):
    if f == 4:
        return kneel()
    if f == 5:
        return kneel(1)
    height, lean, rear, heel, front, lift = [
        (0.546, 7, -0.047, 0, 0.063, 0),
        (0.489, 17, -0.053, 0, 0.093, 0.027),
        (0.416, 25, -0.058, 4, 0.171, 0),
        (0.340, 32, -0.130, 43, 0.171, 0),
    ][f]
    R, r = body(height, -0.018, lean, 1 + f, 1.5 * f)
    leg(R, r, "Right", -1, rear, heel, width=0.091)
    leg(R, r, "Left", 1, front, 0, lift, 0.12, 0.24)
    arm(R, "Right", [-0.43 + 0.06 * f, -1, -0.14 + 0.09 * f], [0.1, -1, 0.55 - 0.1 * f])
    arm(R, "Left", [0.34, -1, -0.14], [-0.12, -1 + 0.12 * f, 0.46 + 0.12 * f])
    return R, r


# The leading knee folds under the body after the boot lands. The opposite
# knee swings through seven ticks later.
step = [
    (-0.125, 67, 0),
    (-0.098, 60, 0.014),
    (-0.047, 30, 0.014),
    (0.109, 7, 0.017),
    (0.24, -9, 0.008),
    (0.196, 0, 0),
    (0.147, 0, 0),
    (0.095, 0, 0),
    (0.043, 2, 0),
    (-0.009, 11, 0),
    (-0.071, 33, 0),
    (-0.129, 57, 0),
    (-0.126, 68, 0),
    (-0.125, 69, 0),
]


def creep(f):
    y = [
        0.234,
        0.252,
        0.263,
        0.268,
        0.272,
        0.274,
        0.266,
        0.258,
        0.25,
        0.254,
        0.258,
        0.251,
        0.24,
        0.233,
    ][f]
    tilt = [55, 55, 53, 51, 50, 49, 47, 46, 45, 44, 43, 43, 47, 51][f]
    phase = np.cos(f * np.pi / 7)
    R, r = body(y, -0.016, tilt, phase * 9, phase * 8, 0.01 * phase)
    for side, h, offset in [("Left", 1, 7), ("Right", -1, 0)]:
        t = (f + offset) % 14
        foot = step[t]
        if side == "Left" and f in (0, 1, 2, 3, 4):
            foot = [
                (0.171, 0, 0),
                (0.119, 0, 0),
                (0.067, 0, 0),
                (-0.004, 14, 0),
                (-0.081, 42, 0),
            ][f]
        if side == "Left" and f in (5, 6, 7, 8, 9):
            foot = [
                (-0.169, 68, 0),
                (-0.173, 69, 0),
                (-0.16, 67, 0),
                (-0.109, 56, 0),
                (-0.058, 34, 0.006),
            ][f - 5]
        if side == "Left" and f >= 10:
            foot = [(0.13, 0, 0.047), (0.211, -9, 0.025), (0.22, -4, 0), (0.196, 0, 0)][
                f - 10
            ]
        leg(R, r, side, h, *foot, width=0.104 + 0.009 * h, spread=0.17 + 0.06 * h)
        reach = np.cos(t * np.pi / 7)
        arm(
            R,
            side,
            [h * 0.55, -1, -0.51 + 0.69 * reach],
            [h * -0.1, -0.82 - 0.18 * reach, 0.8 - 0.51 * reach],
        )
    return R, r


def braking(f):
    height = [0.556, 0.561, 0.527, 0.535, 0.53, 0.533][f]
    R, r = body(
        height, -0.016, [7, 1, -3, -1, 2, 5][f], [-18, -23, -24, -17, -9, -3][f]
    )
    right = [
        (-0.186, 46, 0.09),
        (0.062, 13, 0.075),
        (0.196, -12, 0),
        (0.133, 0, 0),
        (0.06, 0, 0),
        (-0.012, 0, 0),
    ][f]
    left = [
        (-0.096, 28, 0.044),
        (-0.166, 43, 0.038),
        (-0.201, 54, 0.034),
        (-0.159, 49, 0.042),
        (-0.082, 33, 0.036),
        (-0.019, 15, 0.023),
    ][f]
    leg(R, r, "Right", -1, *right, width=0.058)
    leg(R, r, "Left", 1, *left, width=0.061)
    w = [0.65, 0.9, 1, 0.85, 0.58, 0.3][f]
    arm(R, "Left", [0.42, -1, 0.27 * w], [-0.27, -1 + 1.12 * w, 0.36 + 0.7 * w])
    arm(R, "Right", [-0.38, -1, -0.95 * w], [0.04, -1, 0.41])
    return R, r


def pose(index, frame, count):
    f = frame
    if index == 15:
        p = drop(f + 1)
    elif index == 16:
        p = drop(3 - f)
    elif index == 17:
        p = kneel(0, 0.8 * np.sin(2 * np.pi * f / count))
    elif index == 18:
        p = kneel([0.53, 1][f])
    elif index == 19:
        p = kneel([0.53, 0][f])
    elif index == 20:
        p = creep(f)
    elif index == 21:
        p = walk(0) if f == 0 else drop(f - 1 if f < 5 else 5)
    elif index == 22:
        if f == 0:
            p = kneel(0.53)
        elif f < 4:
            p = drop(4 - f)
        else:
            p = walk((f - 4) * 0.05)
    elif index == 23:
        p = braking(f) if f < 6 else drop(f - 6 if f < 10 else 5)
    elif index == 24:
        if f == 0:
            p = kneel()
        elif f < 4:
            p = drop(4 - f)
        else:
            R, r = body(0.523, -0.02, 14, -7)
            leg(R, r, "Right", -1, -0.094, 43, 0.083, 0.061)
            leg(R, r, "Left", 1, 0.022, 0, 0, 0.063)
            arm(R, "Right", [-0.35, -1, -0.62], [0.1, -0.42, 1])
            arm(R, "Left", [0.29, -1, 0.07], [-0.09, -0.63, 0.98])
            p = R, r
    else:
        raise ValueError(index)
    return *p, "none"

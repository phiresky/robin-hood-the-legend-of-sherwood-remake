"""Two-handed combat poses. Coordinates use actor left, up, forward."""

from common import J, a, align, bind, feet, fk, idle, norm, np, rotate, sides, unit

# Signed shaft spans in front and side views, followed by the grip midpoint
# relative to the shoulders (hundredths of height), chest yaw and lean.
ready = (-87, -32, 102, 3, -14, 18, 24, 13)
up = (-72, -116, -98, -9, 2, 14, -28, 18)
cross = (-104, -53, -79, -2, -10, 19, -31, 22)
stab = (37, -58, -129, 9, -11, 19, -63, 32)
returning = (-102, -7, -87, 6, -13, 19, -34, 19)
raise_l = (-72, 9, 108, 5, -10, 20, 36, 13)
block = (-137, -19, 4, 0, -12, 25, 0, 20)
cut = (-75, -68, 116, -12, -15, 17, 51, 29)
parry1 = (-95, -56, 90, 3, -10, 20, 28, 16)
parry2 = (-94, -80, 10, 5, -8, 22, 4, 17)
parry3 = (-83, -109, -75, 0, -5, 18, -32, 15)
reverse1 = (-104, 16, 85, 5, -13, 21, 30, 10)
reverse2 = (-113, 56, 85, 2, -13, 23, 33, 8)
reverse3 = (-110, 88, 52, 2, -11, 20, 24, 5)
low = (-11, 73, -135, 12, -20, 17, -49, 48)
low_l = (-64, -116, -105, -9, -18, 20, -42, 33)
low1 = (-86, -42, 100, 5, -16, 20, 27, 19)
low2 = (-84, -54, 61, 6, -19, 22, 22, 25)
low3 = (-109, -85, -19, 3, -24, 14, -9, 37)
low4 = (-105, 20, 87, 4, -18, 21, 34, 21)
low5 = (-114, 60, 78, 3, -21, 18, 30, 31)
low6 = (-116, 63, 48, 3, -24, 15, 20, 39)
thrust1 = (-65, 1, 118, 3, -12, 15, 39, 9)
thrust2 = (-94, -80, -4, 4, -11, 18, 2, 15)
thrust3 = (-43, -134, -91, -1, -11, 18, -40, 24)
push = (-138, 1, -3, 0, -12, 27, 0, 32)
sweep_r = [
    ready,
    (-118, -69, 44, -7, -13, 21, 20, 19),
    (-89, -91, 100, -18, -15, 14, 47, 30),
    (-28, -99, 135, -21, -9, 9, 65, 35),
    (-131, -27, 11, -11, -16, 18, 7, 27),
    (48, -98, -132, 12, -9, 16, -60, 18),
]
sweep_l = [
    ready,
    (-20, -94, 32, 12, 5, 16, 14, 9),
    (-7, -136, -44, 23, 7, 9, -26, 2),
    (-54, -121, -100, 20, 12, 6, -50, -12),
    (-125, 53, -54, 12, 0, 16, -24, 6),
    (-26, -94, -133, -7, -8, 19, -48, 32),
]


def hit(a, b, c, d):
    return [ready, a, b, c, c, d]


clips = {
    67: hit(up, cross, stab, returning),
    68: hit(raise_l, block, cut, (-120, -54, -49, 5, -13, 21, -24, 18)),
    69: hit(parry1, parry2, parry3, parry2),
    70: hit(reverse1, reverse2, reverse3, reverse1),
    71: hit(
        (-63, -122, -91, -6, 0, 14, -28, 19),
        (-90, -44, -103, 1, -14, 18, -37, 28),
        low,
        returning,
    ),
    72: hit(raise_l, (-135, -35, 7, 0, -15, 23, 0, 23), low_l, parry2),
    73: hit(low1, low2, low3, low2),
    74: hit(low4, low5, low6, low5),
    75: hit(thrust1, thrust2, thrust3, thrust2),
    76: [
        ready,
        (-129, -39, 7, 4, -13, 11, 0, 10),
        (-117, -69, -27, 0, -6, 10, -16, -7),
        (-138, 3, 2, 1, -5, 18, 0, 15),
        push,
        push,
        (-136, -18, 6, 0, -11, 23, 3, 19),
    ],
    77: sweep_r,
    78: sweep_l,
    79: sweep_r
    + [
        (70, 40, -114, 17, 2, 12, -89, 20),
        (-103, 63, -40, 10, 9, 10, -28, 12),
        (-96, -30, 93, 4, 1, 18, 42, 19),
        raise_l,
    ],
    80: sweep_l
    + [
        (-55, 83, 131, -21, -7, 11, 63, 32),
        (-132, -5, 78, -18, -9, 16, 42, 27),
        (-84, -87, 24, -6, -13, 20, 13, 22),
        (-45, -60, 98, 1, -11, 22, 39, 28),
    ],
}
clips[81] = clips[79]
clips[82] = clips[80]
finish = (-7, 93, 134, 0, -23, 14, 4, 63)
clips[83] = [
    ready,
    (25, -21, 93, -17, -16, 13, -42, 31),
    (10, -77, 98, -16, -12, 14, -112, 35),
    (138, 0, -14, -7, -17, -17, -176, 52),
    (122, 1, 48, -10, -14, -14, -200, 38),
    (89, 17, 97, 9, -15, -15, -233, 21),
    (88, 41, 97, 17, 4, -13, -249, 10),
    (39, 49, 131, 12, 21, 6, -298, -17),
    (15, -138, -80, 2, 8, 18, -343, 14),
    finish,
    finish,
    (-9, 57, 132, 0, -16, 16, 1, 53),
    low4,
]


def bend(R, chain, base, target, pole):
    i, j, k = chain
    u, v = bind[j] - bind[i], bind[k] - bind[j]
    axis = unit(target - base)
    distance = np.clip(
        norm(target - base), abs(norm(u) - norm(v)) + 0.0001, norm(u) + norm(v) - 0.0001
    )
    along = (distance**2 + u @ u - v @ v) / (2 * distance)
    d = axis * along + unit(pole - axis * (axis @ pole)) * np.sqrt(
        max(0, u @ u - along**2)
    )
    R[i] = align(u, d)
    R[j] = align(v, axis * distance - d)


def pose(index, frame, count):
    assert count == len(clips[index])
    x, dy, z, mx, my, mz, yaw, lean = clips[index][frame]
    shaft = unit(np.array([x, (0.545 * z - dy) / 0.839, z]))
    spin = index == 83
    orbit = (
        [0, -44, -97, -149, -174, -211, -253, -310, -350, -360, -360, -360, -360][frame]
        if spin
        else 0
    )
    turn = rotate("y", orbit)
    R, r = idle()
    push_phase = index == 76 and frame in (4, 5)
    reach = 0.10 if push_phase else 0.052 if lean > 28 else 0.006
    r[:] = turn @ np.array([0, 0.508 - max(0, lean - 12) * 0.00165, reach])
    stride = 0.19 if push_phase else 0.145
    r[1] -= 0.055 if push_phase else 0
    R[a.hip] = turn @ rotate("y", 17)
    for n, w in [
        ("Spine02", 0.58),
        ("Spine01", 0.83),
        ("Spine", 1),
        ("LeftShoulder", 1),
        ("RightShoulder", 1),
    ]:
        R[J[n]] = (
            turn
            @ rotate("x", lean * w)
            @ rotate("y", ((yaw - orbit + 180) % 360 - 180) * w)
        )
    for n in ("neck", "Head", "head_end", "headfront"):
        R[J[n]] = turn @ rotate("x", lean * 0.47)
    legs = []
    for s, h, _ in sides:
        i, j, k, l = [J[s + n] for n in ("UpLeg", "Leg", "Foot", "ToeBase")]
        forward = h == -1
        lift = (
            0.09
            if spin
            and ((frame in (1, 2, 7) and forward) or (frame in (5, 8) and not forward))
            else 0
        )
        F = (
            turn
            @ rotate("y", h * 14)
            @ rotate("x", 26 if not forward and reach > 0.04 else 0)
        )
        R[k] = R[l] = F
        foot = turn @ np.array(
            [h * 0.101, lift - (feet[s] @ F.T)[:, 1].min(), -h * stride]
        )
        hip = R[a.hip] @ (bind[i] - bind[a.hip])
        d = foot - r - hip
        r[1] = min(
            r[1],
            foot[1]
            - hip[1]
            + np.sqrt(
                max(
                    0,
                    (norm(bind[j] - bind[i]) + norm(bind[k] - bind[j]) - 0.002) ** 2
                    - d[0] ** 2
                    - d[2] ** 2,
                )
            ),
        )
        legs.append(((i, j, k), hip, foot, turn @ np.array([h * 0.32, 0.05, 1])))
    for chain, hip, foot, pole in legs:
        bend(R, chain, r + hip, foot, pole)
    p = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    mid = (p[J["LeftArm"]] + p[J["RightArm"]]) * 0.5 + np.array([mx, my, mz]) * 0.01
    arms = []
    for s, h, _ in sides:
        i, j, k = [J[s + n] for n in ("Arm", "ForeArm", "Hand")]
        arms.append(
            (
                (i, j, k),
                p[i] + h * 0.125 * shaft,
                norm(bind[j] - bind[i]) + norm(bind[k] - bind[j]) - 0.002,
                h,
            )
        )
    # Project the shared grip into the reach of both arms while keeping its spacing.
    for _ in range(12):
        for _, origin, radius, h in arms:
            d = mid - origin
            if norm(d) > radius:
                mid = origin + unit(d) * radius
    for chain, origin, radius, h in arms:
        i, j, k = chain
        bend(
            R,
            chain,
            p[i],
            mid - h * 0.125 * shaft,
            turn @ np.array([h * 0.77, -1, -0.38]),
        )
        R[k] = R[j]
    return R, r, ("staff", shaft)

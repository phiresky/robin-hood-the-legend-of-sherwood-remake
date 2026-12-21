"""Robin's bow sequences. X is anatomical left, Y is up, Z points downrange."""

from common import J, a, align, bind, feet, fk, idle, norm, np, rotate, sides, unit

# Stance fraction, left foot lift, shoulder yaw and lateral head turn,
# then left grip, string hand and upper limb direction. The step at 6-7
# widens the stance as Robin turns his left shoulder toward the target.
_EQUIP = [
    (0, 0, -6, 0, (0.205, 0.470, 0.066), (-0.205, 0.467, 0.068), (0.06, 1, 0.04)),
    (0, 0, -8, 3, (0.205, 0.796, 0.192), (-0.203, 0.483, 0.070), (0.27, 0.49, 0.82)),
    (0, 0, 6, 6, (0.132, 0.971, 0.037), (-0.226, 0.527, 0.072), (0.16, 0.88, 0.40)),
    (0, 0, 19, 12, (0.076, 1.016, -0.075), (-0.242, 0.573, 0.078), (0.23, 0.93, 0.27)),
    (0, 0, 28, 16, (-0.030, 0.950, -0.129), (-0.247, 0.622, 0.071), (0.21, 0.89, 0.41)),
    (
        0.08,
        0,
        10,
        6,
        (-0.125, 0.742, 0.138),
        (-0.175, 0.625, 0.166),
        (-0.16, 0.94, 0.33),
    ),
    (
        0.25,
        0.155,
        -17,
        0,
        (-0.137, 0.638, 0.184),
        (-0.151, 0.735, 0.111),
        (-0.32, 0.93, -0.12),
    ),
    (
        0.56,
        0.074,
        -41,
        0,
        (-0.142, 0.594, 0.213),
        (-0.133, 0.790, 0.057),
        (-0.48, 0.86, -0.11),
    ),
    (
        0.90,
        0.014,
        -63,
        -4,
        (-0.101, 0.568, 0.277),
        (-0.106, 0.812, -0.035),
        (-0.75, 0.63, 0.03),
    ),
]
# Source 100: reach the quiver, clear the crown, nock, extend and draw.
# The standby position is also the last equip and release frame.
_LOAD = [
    ((-0.067, 0.566, 0.319), (-0.136, 0.796, -0.086), (-0.82, 0.54, 0.11), -63, 0),
    ((-0.072, 0.564, 0.322), (0.072, 0.882, -0.113), (-0.82, 0.54, 0.11), -58, 3),
    ((-0.073, 0.566, 0.328), (0.010, 1.025, -0.091), (-0.79, 0.58, 0.11), -52, 8),
    ((-0.071, 0.597, 0.333), (-0.117, 0.814, 0.136), (-0.71, 0.70, 0.08), -51, 10),
    ((-0.069, 0.665, 0.383), (-0.106, 0.671, 0.177), (-0.48, 0.876, -0.025), -63, 8),
    ((-0.068, 0.729, 0.446), (-0.089, 0.708, 0.144), (-0.30, 0.953, 0.01), -77, 4),
]
_HIGH = [0, 0.5, 1]


def _joint(R, first, second, end, base, goal, pole, grip=None):
    """Two rigid segments. Project off-axis elbow and knee hints onto the bend plane."""
    i, j, k = J[first], J[second], J[end]
    upper = bind[j] - bind[i]
    lower = bind[k] - bind[j]
    if grip is not None:
        lower = lower + grip
    A, L = norm(upper), norm(lower)
    delta = goal - base
    axis = unit(delta)
    d = np.clip(norm(delta), abs(A - L) + 0.0001, A + L - 0.00006)
    bend = np.asarray(pole, float)
    bend = unit(bend - axis * (axis @ bend))
    along = (d * d + A * A - L * L) / (2 * d)
    first_vec = along * axis + np.sqrt(max(0, A * A - along * along)) * bend
    R[i] = align(upper, first_vec)
    R[j] = align(lower, d * axis - first_vec)
    if grip is not None:
        R[k] = R[j]


def _plant(R, root, step, lift):
    legs = []
    for side, h, _ in sides:
        yaw = h * 5 - (63 - 14 * h) * step
        F = rotate("y", yaw) @ rotate("x", 19 * lift / 0.155 if h > 0 else 0)
        R[J[side + "Foot"]] = R[J[side + "ToeBase"]] = F
        local = R[a.hip] @ (bind[J[side + "UpLeg"]] - bind[a.hip])
        # Keep the rear heel planted while the lead boot clears the ground.
        x = (0.104 - 0.073 * step) * h
        z = (0.032 + 0.176 * step) * h
        if h > 0:
            z += 0.060 * lift / 0.155
        goal = np.array(
            [x, -(feet[side] @ F.T)[:, 1].min() + (lift if h > 0 else 0.0), z]
        )
        u, l, k = (J[side + n] for n in ("UpLeg", "Leg", "Foot"))
        span = norm(bind[u] - bind[l]) + norm(bind[l] - bind[k]) - 0.0005
        separation = norm((goal - root - local)[[0, 2]])
        cap = goal[1] - local[1] + np.sqrt(max(0, span**2 - separation**2))
        root[1] = min(root[1], cap)
        legs.append((side, local, goal, rotate("y", yaw + h * 6)[:, 2]))
    for side, local, goal, pole in legs:
        _joint(R, side + "UpLeg", side + "Leg", side + "Foot", root + local, goal, pole)


def _body(step, lift, chest, look, nod, lean, roll):
    R, r = idle()
    r[:] = (
        -0.016 * lift / 0.155,
        0.552 - 0.027 * step,
        0.026 * step - 0.037 * lift / 0.155,
    )
    hips = -64 * step + chest * 0.16 * (1 - step)
    R[a.hip] = rotate("y", hips)
    _plant(R, r, step, lift)
    for name, w in [
        ("Spine02", 0.35),
        ("Spine01", 0.74),
        ("Spine", 1.0),
        ("LeftShoulder", 1.0),
        ("RightShoulder", 1.0),
    ]:
        R[J[name]] = (
            rotate("z", roll * w)
            @ rotate("x", lean)
            @ rotate("y", hips * (1 - w) + chest * w)
        )
    for name in ("neck", "Head", "head_end", "headfront"):
        R[J[name]] = rotate("y", look) @ rotate("x", nod) @ rotate("z", roll * 0.35)
    return R, r


def pose(index, frame, count):
    if not (98 <= index <= 107 and 0 <= frame < count):
        raise ValueError((index, frame, count))
    step, lift, look, lean, roll = 1.0, 0.0, -5.0, 6.0, 0.0
    drawn = False
    pull = 0.0
    equip = frame if index == 98 else 8 - frame if index == 99 else 9
    load = frame if index == 100 else [5, 3, 2, 1, 0][frame] if index == 101 else 0
    if equip < 9:
        step, lift, chest, look, left, right, axis = _EQUIP[equip]
        lean = [3, 3, 0, -2, -1, 6, 8, 7, 6][equip]
        nod = [1, -4, -7, -8, -3, 11, 15, 12, 4][equip]
        roll = [0, 1, 4, 5, 6, 5, -2, -2, 0][equip]
    elif (
        index in (102, 103, 104, 105)
        or index == 100
        and frame == 6
        or index in (106, 107)
        and frame < 3
    ):
        high = (
            _HIGH[frame]
            if index == 102
            else _HIGH[2 - frame]
            if index == 103
            else float(index in (105, 107))
        )
        release = frame if index in (106, 107) else 0
        pull = 1.0
        drawn = release < 2
        chest = -83 + release * 2
        nod = -3 - 19 * high
        lean = 9 - 7 * high
        roll = 1 + 3 * high
        left = (-0.073, 0.765 + 0.158 * high - 0.009 * release, 0.49 - 0.027 * high)
        right = (
            -0.096 - 0.009 * release,
            0.753 + 0.009 * high,
            0.109 - 0.031 * release,
        )
        axis = (-0.145, 0.984, -0.01 - 0.398 * high)
    else:
        left, right, axis, chest, nod = _LOAD[load]
        drawn = load >= 4
        pull = [0.0, 0.0, 0.0, 0.21, 0.43, 0.78][load]
        lean = [6, 3, 2, 5, 7, 8][load]
    R, r = _body(step, lift, chest, look, nod, lean, roll)
    points = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    for side, h, goal in [("Left", 1, left), ("Right", -1, right)]:
        pole = np.array([h * 0.81, -0.95, -0.23])
        if side == "Right":
            pole = pole * (1 - step) + step * np.array(
                [-1.0, -0.1 + 0.42 * pull, -0.98]
            )
            if load in (1, 2):
                pole = np.array([-0.91, 0.67, -0.74])
        elif equip < 5:
            pole = np.array([1.0, -0.45, -0.64])
        else:
            pole = np.array([0.22, -1.0, -0.23])
        _joint(
            R,
            side + "Arm",
            side + "ForeArm",
            side + "Hand",
            points[J[side + "Arm"]],
            np.asarray(goal),
            pole,
            np.array([0.021 * h, -0.029, 0.006]),
        )
    gear = "none" if equip == 0 else ("bow", unit(np.array(axis, float)), drawn)
    return R, r, gear

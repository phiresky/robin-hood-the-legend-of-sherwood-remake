"""Robin standing, stepping and running in the local motion frame."""

from common import (
    J,
    a,
    aim,
    align,
    bind,
    feet,
    fk,
    idle,
    mix,
    norm,
    np,
    rotate,
    sides,
    unit,
    walk,
)


def _torso(R, lean, yaw, roll=0, look=0, nod=0):
    for bone, fraction in [
        ("Spine02", 0.36),
        ("Spine01", 0.74),
        ("Spine", 1),
        ("LeftShoulder", 1),
        ("RightShoulder", 1),
    ]:
        R[J[bone]] = rotate("z", roll) @ rotate("x", lean) @ rotate("y", yaw * fraction)
    for bone in ("neck", "Head", "head_end", "headfront"):
        R[J[bone]] = rotate("y", look) @ rotate("x", nod)


def _arm(R, side, upper, lower):
    aim(R, side + "Arm", side + "ForeArm", upper)
    aim(R, side + "ForeArm", side + "Hand", lower)
    R[J[side + "Hand"]] = R[J[side + "ForeArm"]]


def _plant(R, root, goals):
    """Fit the ankle from boot clearance, keeping the knee facing forward."""
    legs = []
    for side, h, _ in sides:
        x, z, pitch, lift, yaw = goals[side]
        i, j, k, l = [J[side + n] for n in ("UpLeg", "Leg", "Foot", "ToeBase")]
        foot = rotate("y", yaw) @ rotate("x", pitch)
        R[k] = R[l] = foot
        goal = np.array([x, lift - np.min(feet[side] @ foot[1]), z])
        local = R[a.hip] @ (bind[i] - bind[a.hip])
        A, L = norm(bind[j] - bind[i]), norm(bind[k] - bind[j])
        spacing = norm((goal - root - local)[[0, 2]])
        cap = goal[1] - local[1] + np.sqrt((A + L - 0.001) ** 2 - spacing**2)
        root[1] = min(root[1], cap)
        legs.append((i, j, k, local, goal, A, L, h, yaw))
    for i, j, k, local, goal, A, L, h, yaw in legs:
        base = root + local
        v = goal - base
        d = norm(v)
        axis = v / d
        forward = rotate("y", yaw * 0.62 + h * 4)[:, 2]
        pole = unit(forward - axis * (axis @ forward))
        along = (A * A - L * L + d * d) / (2 * d)
        knee = base + axis * along + pole * np.sqrt(max(0, A * A - along * along))
        R[i] = align(bind[j] - bind[i], knee - base)
        R[j] = align(bind[k] - bind[j], goal - knee)
    return R, root


# Forward ankle position, boot pitch and sole clearance. Right leg leads.
_RUN = [
    (-0.071, 52, 0.151),
    (0.004, 32, 0.131),
    (0.079, 9, 0.063),
    (0.151, 0, 0.018),
    (0.234, -16, 0),
    (0.158, -3, 0),
    (0.037, 0, 0),
    (-0.081, 15, 0),
    (-0.192, 48, 0),
    (-0.267, 66, 0.016),
    (-0.328, 72, 0.040),
    (-0.355, 75, 0.055),
    (-0.325, 77, 0.078),
    (-0.272, 74, 0.096),
    (-0.225, 66, 0.112),
    (-0.166, 60, 0.137),
]
_STEPS = [
    (-0.035, 19, 0.015),
    (0.036, 12, 0.036),
    (0.106, 1, 0.019),
    (0.155, -7, 0),
    (0.10, 0, 0),
    (0.048, 0, 0),
    (-0.008, 0, 0),
    (-0.065, 0, 0),
    (-0.12, 0, 0),
    (-0.165, 9, 0),
    (-0.151, 34, 0),
    (-0.098, 30, 0.008),
]


def _cycle(f, running=False):
    R, root = idle()
    keys = _RUN if running else _STEPS
    n = len(keys)
    u = f * 2 * np.pi / n
    swing = np.sin(u)
    lean = 17 + 3 * swing**2 if running else 6
    root[:] = [
        0.009 * np.cos(u),
        (0.567 - 0.071 * swing**2 if running else 0.533 - 0.013 * swing**2),
        -0.035 if running else -0.012,
    ]
    R[a.hip] = rotate("y", (13 if running else 6) * swing)
    _torso(
        R,
        lean,
        (-24 if running else -8) * swing,
        -2 * np.cos(u),
        -4 * swing,
        9 if running else 5,
    )
    goals = {}
    for side, h, _ in sides:
        z, pitch, lift = keys[(f + (n // 2 if h > 0 else 0)) % n]
        goals[side] = (h * 0.049, z, pitch, lift, 3 * h)
        drive = h * swing
        if running:
            _arm(
                R,
                side,
                [0.22 * h, -1, -0.38 + 0.81 * drive],
                [h * (-0.2 - 0.29 * drive), 0.14 + 0.54 * drive, 1],
            )
        else:
            _arm(
                R,
                side,
                [0.22 * h, -1, -0.18 + 0.28 * drive],
                [-0.12 * h, -1, 0.44 + 0.22 * drive],
            )
    return _plant(R, root, goals)


def _standing(bored, breath=0, look=0, nod=0):
    R, root = idle()
    root[:] = [-0.017 * bored, 0.555 + 0.004 * breath, -0.008]
    _torso(R, 3 - 5 * bored, -6 + 13 * bored, 2 * bored + 0.7 * breath, look, nod)
    if bored:
        _arm(R, "Right", [-0.92, -0.62, -0.34], [0.65, -0.69, 0.45])
        _arm(R, "Left", [0.77, -0.32, 0.54], [0.14, 0.88, 0.59])
    else:
        _arm(R, "Right", [-0.27, -1, -0.14], [0.04, -1, 0.43])
        _arm(R, "Left", [0.25, -1, -0.21], [0.06, -1, 0.24])
    return _plant(
        R,
        root,
        {
            "Left": (0.081 + 0.052 * bored, 0.046 - 0.032 * bored, 0, 0, 14),
            "Right": (-0.097 - 0.034 * bored, -0.042, 0, 0, -18),
        },
    )


def _handoff(f):
    pair = mix(_standing(1), _standing(0), (f + 1) / 6)
    R, _root = pair
    left = [
        ([0.69, -0.38, 0.67], [-0.65, 0.58, 0.82]),
        ([0.28, -0.85, 0.58], [-0.94, -0.44, 0.55]),
        ([0.18, -1, 0.25], [-0.93, -0.62, 0.35]),
        ([0.31, -1, -0.24], [-0.28, -0.91, 0.56]),
        ([0.24, -1, -0.16], [0.09, -1, 0.22]),
    ]
    right = [
        ([-0.51, -1, -0.37], [0.14, -1, 0.49]),
        ([-0.36, -1, -0.38], [0.48, -0.81, 0.59]),
        ([-0.25, -1, 0.08], [0.34, -0.67, 1]),
        ([-0.25, -1, -0.08], [0.17, -0.87, 0.69]),
        ([-0.25, -1, -0.34], [0.21, -0.85, 0.57]),
    ]
    _arm(R, "Right", *right[f])
    _arm(R, "Left", *left[f])
    return pair


def _frame(index, f, count):
    if index == 0:
        return _standing(1, np.sin(f * np.pi / 3), -5, 1)
    if index == 1:
        return _standing(
            1,
            np.sin(f * np.pi / 4),
            [-5, 12, 24, 17, 1, -17, -29, -16][f],
            [1, -1, -3, -1, 2, 1, -1, 0][f],
        )
    if index == 2:
        return _handoff(f)
    if index == 3:
        if f == 0:
            return _standing(0)
        if f == 6:
            return _standing(1)
        return _handoff(5 - f)
    if index == 4:
        u = 2 * np.pi * f / count
        R, r = _standing(0, np.sin(u), 21 * np.sin(u - 0.35), 2 + 3 * np.cos(u))
        # A small shift of weight accompanies the glance.
        for s, h, _ in sides:
            R[J[s + "Arm"]] = rotate("x", h * 6 * np.sin(u)) @ R[J[s + "Arm"]]
        return R, r
    if index == 5:
        return mix(_standing(0), walk(0), 0.78 + 0.18 * f)
    if index == 6:
        return mix(walk(0), _standing(0), 0.85 + 0.15 * f)
    if index in (8, 9):
        # The turn advances in heading outside the local pose.
        return _cycle(f if index == 8 else [0, 2, 3, 4, 6, 8, 9, 10][f])
    if index == 10:
        return mix(_standing(0), _cycle(0, True), 0.25 + 0.46 * f)
    if index == 11:
        R, r = mix(
            _cycle([2, 3, 4, 5, 6, 7][f], True),
            _standing(0),
            [0.19, 0.23, 0.20, 0.38, 0.72, 0.95][f],
        )
        _torso(R, [8, 1, -6, -5, 0, 3][f], [-9, -16, -20, -16, -10, -6][f], nod=3)
        return R, r
    if index == 12:
        return mix(walk(0.97), _cycle(0, True), 0.7 + 0.17 * f)
    if index == 13:
        return mix(
            _cycle([0, 2, 4, 6, 7, 8][f], True),
            walk([0, 0.09, 0.21, 0.37, 0.45, 0.5][f]),
            [0.06, 0.08, 0.19, 0.52, 0.86, 1][f],
        )
    if index == 14:
        return _cycle(f, True)
    raise ValueError(index)


def pose(index, frame, count):
    R, root = _frame(index, frame, count)
    # Interpolating joint rotations changes the sole height. Correct only
    # penetration so that an airborne stride keeps its clearance.
    if index in (2, 3, 5, 6, 10, 11, 12, 13):
        M = fk(R, root)
        minimum = 0.0
        for side, h, _ in sides:
            k = J[side + "Foot"]
            ankle = (M[k, :3, 3] - a.origin) / a.height
            minimum = min(minimum, ankle[1] + np.min(feet[side] @ R[k, 1]))
        root[1] -= minimum
    return R, root, "none"

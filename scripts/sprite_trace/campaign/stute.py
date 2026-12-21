"""Stuteley's movement cycles and gestures in local, height-normalized coordinates."""

from common import J, a, feet, fk, idle, mix, np, rotate, sides
from crouch import body, leg
from stride import _arm, _plant, _torso

# Right boot, from first frame onward. Each entry is forward travel relative
# to the hips, toe pitch in degrees and clearance under the sole.
_WALK = [
    (-0.207, 20, 0),
    (-0.231, 32, 0),
    (-0.246, 40, 0.009),
    (-0.233, 49, 0.028),
    (-0.178, 49, 0.042),
    (-0.10, 37, 0.046),
    (-0.015, 21, 0.037),
    (0.068, 6, 0.032),
    (0.136, -8, 0.026),
    (0.181, -14, 0.018),
    (0.199, -13, 0.008),
    (0.189, -9, 0),
    (0.155, -3, 0),
    (0.119, 0, 0),
    (0.083, 0, 0),
    (0.047, 0, 0),
    (0.011, 0, 0),
    (-0.025, 0, 0),
    (-0.061, 0, 0),
    (-0.097, 0, 0),
    (-0.133, 3, 0),
    (-0.169, 9, 0),
]
_RUN = [
    (-0.143, 57, 0.136),
    (-0.044, 41, 0.122),
    (0.054, 19, 0.082),
    (0.153, -3, 0.037),
    (0.230, -19, 0),
    (0.139, -4, 0),
    (0.029, 1, 0),
    (-0.083, 17, 0),
    (-0.198, 39, 0),
    (-0.287, 60, 0.014),
    (-0.35, 76, 0.061),
    (-0.355, 85, 0.111),
    (-0.34, 87, 0.146),
    (-0.314, 83, 0.162),
    (-0.275, 78, 0.167),
    (-0.221, 70, 0.155),
]
_STAIR = [
    (0.046, 8, 0.014),
    (0.009, 3, 0),
    (-0.032, 4, 0),
    (-0.066, 12, 0),
    (-0.114, 23, 0),
    (-0.172, 42, 0.014),
    (-0.203, 50, 0.03),
    (-0.189, 46, 0.045),
    (-0.123, 38, 0.062),
    (-0.011, 18, 0.057),
    (0.09, -6, 0.037),
    (0.103, -8, 0.012),
]


def _stride(k, cycle):
    run = cycle is _RUN
    phase = 2 * np.pi * k / len(cycle)
    swing = np.sin(phase) if run else -np.cos(phase)
    R, r = idle()
    r[:] = (
        0.016 * np.cos(phase + 1.5 * (not run)),
        (0.559 - 0.056 * swing**2 if run else 0.55 - 0.025 * swing**2),
        (-0.045 if run else -0.019),
    )
    R[a.hip] = rotate("y", (15 if run else 8) * swing)
    _torso(
        R,
        (23 if run else 12) + 2 * swing**2,
        (-20 if run else -15) * swing,
        -2 * np.cos(phase),
        -4 * swing,
        14 if run else 11,
    )
    goals = {}
    for side, h, _ in sides:
        z, pitch, lift = cycle[(k + (len(cycle) // 2 if h > 0 else 0)) % len(cycle)]
        goals[side] = (h * 0.065, z, pitch, lift, h * 9)
        drive = h * swing
        # His lead wrist tucks inward across his chest. The trailing arm
        # opens out and drops almost straight, even at full speed.
        _arm(
            R,
            side,
            [h * (0.42 - 0.15 * drive), -1, -0.33 + (0.74 if run else 0.52) * drive],
            [
                -h * (0.35 + 0.32 * drive),
                (-0.36 if run else -0.49) + 0.66 * drive,
                0.79 + 0.37 * drive,
            ],
        )
    return _plant(R, r, goals)


def _standing(stage=3, breath=0):
    R, r = idle()
    r[:] = 0, 0.55 + 0.003 * breath, -0.008
    _torso(R, 2 + stage, 5 - 3 * stage, breath * 0.8, 0, 1 + stage * 2 + 2 * breath)
    for side, h, _ in sides:
        upper, lower = [
            ([h * 0.31, -0.76, 0.85], [-h, 0.16 if h < 0 else -0.26, 0.11]),
            ([h * 0.28, -1, 0.58], [-h, -0.34, 0.45]),
            ([h * 0.48, -1, 0.05], [-h * 0.6, -0.84, 0.6]),
            ([h * 0.39, -1, -0.09], [h * 0.04, -1, 0.46]),
        ][stage]
        _arm(R, side, upper, lower)
    return _plant(
        R, r, {"Right": (-0.116, 0.007, 0, 0, -23), "Left": (0.113, -0.01, 0, 0, 21)}
    )


def _kneel(breath=0):
    R, r = body(0.239, -0.018, 47 + breath, 8, 7)
    leg(R, r, "Right", -1, -0.159, 66, width=0.115, spread=0.32)
    leg(R, r, "Left", 1, 0.18, 0, width=0.12, spread=0.29)
    _arm(R, "Right", [-0.42, -1, -0.09], [0.04, -1, 0.12])
    _arm(R, "Left", [0.63, -1, -0.44], [-0.65, -0.61, 0.91])
    return R, r


def _drop(k):
    if k == 0:
        return _standing()
    if k == 4:
        return _kneel()
    y, lean, rear, front, heel = [
        (0.487, 11, 0, 0.104, 0),
        (0.413, 18, -0.045, 0.18, 6),
        (0.327, 31, -0.144, 0.18, 47),
    ][k - 1]
    R, r = body(y, -0.015, lean, k * 3, 2 * k)
    leg(R, r, "Right", -1, rear, heel, width=0.113)
    leg(R, r, "Left", 1, front, 0, 0.035 if k == 1 else 0, width=0.118)
    _arm(R, "Right", [-0.46, -1, 0.1], [0.02, -1, 0.45 - 0.1 * k])
    _arm(R, "Left", [0.44, -1, -0.11], [-0.33, -1 + 0.17 * k, 0.57])
    return R, r


def _creep(k):
    if k == 0:
        return _kneel()
    phase = k * np.pi / 6
    sway = np.cos(phase)
    R, r = body(
        0.24 + 0.039 * np.sin(phase) ** 2,
        -0.019,
        43 + 4 * sway,
        10 * sway,
        6 * sway,
        0.012 * sway,
    )
    steps = [
        (-0.159, 66, 0),
        (-0.081, 45, 0.014),
        (0.079, 16, 0.028),
        (0.212, -12, 0.014),
        (0.203, -8, 0),
        (0.158, 0, 0),
        (0.112, 0, 0),
        (0.056, 0, 0),
        (0.002, 8, 0),
        (-0.055, 24, 0),
        (-0.117, 46, 0),
        (-0.157, 62, 0),
    ]
    for side, h, _ in sides:
        goal = steps[(k + (6 if h > 0 else 0)) % 12]
        if h > 0 and k > 9:
            goal = [(0.217, -7, 0.035), (0.208, 0, 0)][k - 10]
        leg(R, r, side, h, *goal, width=0.125, spread=0.29)
        _arm(
            R,
            side,
            [h * 0.55, -1, -0.29 - 0.47 * h * sway],
            [-0.23 * h, -1, 0.5 + 0.28 * h * sway],
        )
    return R, r


def _brake(k):
    R, r = mix(_stride(k + 2, _RUN), _standing(), [0.09, 0.1, 0.25, 0.44, 0.72, 1][k])
    _torso(R, [14, 7, -4, -1, 3, 5][k], [-16, -16, -15, -9, -6, -4][k], nod=6)
    return R, r


def _move(name, k, n):
    breath = np.sin(k * 2 * np.pi / n)
    if name == "WaitingUprightBored":
        return _standing(0, breath)
    if name == "WaitingUpright":
        return _standing(3, breath)
    if name == "WaitingUprightBoredRandom":
        R, r = _standing([1, 2, 3, 3, 3, 3, 3, 3, 3, 2, 1][k])
        if k in (3, 7):
            _arm(R, "Right", [-0.31, -0.88, 0.75], [0.56, 0.74, 0.96])
        if 4 <= k <= 6:
            _arm(R, "Right", [-0.42, -0.19, 0.93], [0.71, 1, -0.39])
            _torso(R, 6, 6, 4, -17, 13 + 4 * (k == 5))
        return R, r
    if name == "TransitionWaitingUprightBoredWaitingUpright":
        return _standing(k)
    if name == "TransitionWaitingUprightWaitingUprightBored":
        return _standing(3 - k)
    if name == "WalkingUpright":
        return _stride(k, _WALK)
    if name == "RunningUpright":
        return _stride(k, _RUN)
    if name == "WalkingStairs":
        return _stride(k, _STAIR)
    if name == "Turning":
        return _stride([1, 2, 4, 5, 7, 8, 9, 11][k], _STAIR)
    if name == "TransitionWaitingUprightWalkingUpright":
        return mix(_standing(), _stride(0, _WALK), [0.47, 0.96][k])
    if name == "TransitionWalkingUprightWaitingUpright":
        return mix(_stride(0, _WALK), _standing(), [0.61, 1][k])
    if name in (
        "TransitionWalkingUprightRunningUpright",
        "TransitionWaitingUprightRunningUpright",
    ):
        start = (
            _standing() if name.startswith("TransitionWaiting") else _stride(21, _WALK)
        )
        return mix(start, _stride(0, _RUN), [0.19, 0.77][k])
    if name == "TransitionRunningUprightWaitingUpright":
        return _brake(k)
    if name == "TransitionRunningUprightWalkingUpright":
        return mix(
            _stride(3 + k, _RUN), _stride(18 + k, _WALK), [0.08, 0.24, 0.55, 0.81, 1][k]
        )
    if name == "WaitingCrouched":
        return _kneel(breath)
    if name == "WalkingCrouched":
        return _creep(k)
    if name == "TransitionCrouchingDown":
        return _drop(k + 1)
    if name == "TransitionCrouchingUp":
        return _drop(3 - k)
    if name in (
        "TransitionWaitingCrouchedWalkingCrouched",
        "TransitionWalkingCrouchedWaitingCrouched",
    ):
        return mix(
            _kneel(),
            _creep(1),
            [0.22, 0.55][k if name.startswith("TransitionWaiting") else 1 - k],
        )
    if name == "TransitionWalkingUprightWalkingCrouched":
        return _stride(0, _WALK) if not k else _drop(k)
    if name == "TransitionWalkingCrouchedWalkingUpright":
        return _drop(4 - k) if k < 4 else _stride(0, _WALK)
    if name == "TransitionRunningUprightWalkingCrouched":
        return _brake(k) if k < 5 else _drop(k - 4)
    if name == "TransitionWalkingCrouchedRunningUpright":
        return _drop(4 - k) if k < 4 else _stride(0, _RUN)
    return None


def _beggar(k):
    if k == 0:
        return _standing()
    if k < 3:
        R, r = _drop(k)
        for side, h, _ in sides:
            _arm(
                R,
                side,
                [h * 0.81, -0.49, 0.89],
                [-h * 0.74, 1, 0.54 if k == 1 else -0.56],
            )
        return R, r
    R, r = body([0.239, 0.172, 0.135][k - 3], -0.058, [29, 35, 47][k - 3], -8, 6)
    leg(R, r, "Right", -1, 0.151, 32, width=0.033, spread=0.94)
    leg(R, r, "Left", 1, 0.29, -12, width=0.09, spread=0.26)
    if k == 3:
        _arm(R, "Right", [-0.7, 0.09, 0.71], [0.74, 0.61, -0.32])
        _arm(R, "Left", [0.7, 0.07, 0.8], [-0.65, 0.55, -0.24])
    else:
        _arm(R, "Right", [-0.57, -1, 0.21], [0.64, -0.6, 0.57])
        _arm(R, "Left", [0.4, -1, 0.44], [-0.12, 0.47, 1])
    return R, r


def _net(k):
    if k in (0, 9):
        return _standing()
    if k == 1:
        return _standing(2)
    height, lean, yaw, advance = [
        (0.548, 5, -29, 0.02),
        (0.5, 11, -42, 0.085),
        (0.465, 14, -48, 0.12),
        (0.468, 18, -28, 0.14),
        (0.437, 37, 4, 0.204),
        (0.437, 37, 4, 0.204),
        (0.483, 22, 6, 0.137),
    ][k - 2]
    R, r = body(height, advance, lean, yaw, 3)
    leg(R, r, "Right", -1, 2 * advance, 0, 0.043 if k == 3 else 0)
    leg(R, r, "Left", 1, 0.015, advance * 167)
    if k <= 5:
        _arm(R, "Right", [-0.4, 0.15, -0.76], [0.41, 0.84, 0.59])
        _arm(
            R,
            "Left",
            [0.16, -0.71, 0.78],
            [-0.79, 0.26, 0.45] if k < 5 else [0.54, 0.6, -0.12],
        )
    else:
        if k in (6, 7):
            r[2] += 0.047
        for side, h, _ in sides:
            _arm(
                R,
                side,
                [0.23 * h, -0.12 if k == 8 else 0.04, 1],
                [-0.21 * h, -0.67 if k == 8 else 0.12, 1],
            )
    return R, r


def _apple(k):
    # He brings the apple to his mouth, winds up with a high leg kick,
    # then pitches it underhand as the leg swings behind him.
    if k in (0, 15):
        return _standing()
    if k <= 6:
        if k == 1:
            return _standing(2)
        R, r = _standing()
        _torso(R, [4, 1, -2, 2, -2][k - 2], 13, nod=[9, 7, 5, -4, 6][k - 2])
        _arm(
            R,
            "Right",
            [-0.22, -0.64, 0.88],
            [
                [0.86, 0.34, 0.49],
                [0.74, 0.78, 0.26],
                [0.72, 1, -0.28],
                [0.75, 0.95, -0.31],
                [0.72, 1, -0.28],
            ][k - 2],
        )
        return R, r
    y, lean, roll, turn = [
        (0.514, 18, 14, -15),
        (0.463, 27, 26, -32),
        (0.43, 36, 37, -50),
        (0.424, 40, 44, -58),
        (0.428, 41, 46, -58),
        (0.474, 12, 23, -14),
        (0.49, 18, -7, 44),
        (0.516, 14, -4, 24),
    ][k - 7]
    R, r = body(
        y,
        -0.012,
        lean,
        turn,
        roll,
        x=[-0.026, -0.074, -0.105, -0.134, -0.139, -0.086, -0.043, -0.021][k - 7],
    )
    leg(R, r, "Right", -1, 0.005, 0, width=0.102)
    z, lift, pitch, width = [
        (0.081, 0.03, 4, 0.12),
        (0.25, 0.153, -15, 0.173),
        (0.331, 0.334, -18, 0.103),
        (0.331, 0.449, -24, 0.049),
        (0.344, 0.477, -18, 0.061),
        (0.075, 0.212, 22, 0.231),
        (-0.315, 0.096, 45, 0.073),
        (-0.203, 0.107, 47, 0.113),
    ][k - 7]
    leg(R, r, "Left", 1, z, pitch, lift, width)
    if k <= 11:
        _torso(R, lean, turn, roll, look=turn * 0.58, nod=lean * 0.36)
        _arm(
            R,
            "Right",
            [-1, -0.19, -0.25 - 0.58 * (k - 7)],
            [-0.51, 0.19, 0.51 - (k - 7) * 0.61],
        )
        _arm(R, "Left", [0.59, -0.36, 0.8], [0.21, -0.08, 1])
    elif k == 12:
        _arm(R, "Right", [-0.7, -1, -0.2], [0.14, 0.24, 1])
        _arm(R, "Left", [1, 0.16, -0.41], [0.5, -0.4, -1])
    else:
        _arm(R, "Right", [-0.14, -0.43, 1], [0.39, 0.65 if k == 13 else -0.1, 1])
        _arm(R, "Left", [0.69, -0.21, -1], [0.13, -0.84, -0.71])
    return R, r


def _work(name, k):
    if name == "UnlockingDoor":
        R, r = _standing()
        t = np.sin((k - 1) * np.pi * 0.67)
        _torso(R, 9, 4, 3 * t, 22 * t, 9)
        for side, h, _ in sides:
            _arm(R, side, [0.3 * h, -1, 0.12], [-0.88 * h, -0.24 + h * 0.19 * t, 0.79])
        return R, r
    if name == "UnlockingTrap":
        if k in (0, 1, 7, 8, 9):
            return _drop([1, 2, 3, 2, 1][[0, 1, 7, 8, 9].index(k)])
        R, r = _kneel()
        _arm(R, "Right", [-0.06, -1, 0.23], [0.5, -1, 0.29 + 0.57 * (k % 2)])
        _arm(R, "Left", [0.47, -1, -0.28], [-0.6, -0.75, 0.62])
        return R, r
    if k < 4 or k > 16:
        return _drop(min(k, 20 - k))
    R, r = _kneel()
    # Two casts of the loop, with the right hand holding the tail low.
    loop = [0, 0.18, 0.72, 1, 0.68, 0.06, 0, 0.72, 1, 0.68, 0.05, 0.01, 0][k - 4]
    _torso(R, 44 - 17 * loop, 5 + 17 * loop, 8 - 11 * loop, nod=34 - 12 * loop)
    _arm(R, "Right", [-0.33, -1, 0.2], [0.65, -0.43, 0.97])
    _arm(
        R,
        "Left",
        [0.21 + 0.89 * loop, -1 + 1.09 * loop, 0.45],
        [-0.73 + 1.62 * loop, -0.57 + 0.81 * loop, 0.78 - 1.42 * loop],
    )
    return R, r


def _crenel(up, k):
    # Vertical offsets jump when the reference point switches wall layers.
    if up and k == 10:
        return _kneel()
    if not up and k == 0:
        return _standing()
    if (up and k <= 3) or (not up and k >= 6):
        j = k if up else [3, 2, 1, 1, 0, 0][k - 6]
        R, r = body(0.466, 0, [4, -7, -13, 15][j], 0)
        for side, h, _ in sides:
            leg(R, r, side, h, 0.031 * h, 30, 0.06 * (1 + h), 0.064)
            _arm(
                R,
                side,
                [0.24 * h, [1, 0.72, 0.14, -0.7][j], [0.1, 0.94, 1, 0.71][j]],
                [-0.08 * h, [1, 1, 0.72, -0.99][j], [0.07, 0.54, 0.39, 0.51][j]],
            )
        r[1] += (
            [0.303, -0.97, -0.84, -0.5][k]
            if up
            else [-0.39, -0.82, -1.06, -1.06, 0.313, 0.303][k - 6]
        )
        r[2] += (
            [-0.172, -0.218, -0.196, -0.139][k]
            if up
            else [0.133, 0.167, 0.162, 0.162, 0.162, -0.162][k - 6]
        )
    else:
        j = k - 4 if up else [4, 2, 1, 1, 0][k - 1]
        R, r = body(
            [0.45, 0.356, 0.314, 0.283, 0.274, 0.25][j],
            0,
            [32, 46, 54, 49, 43, 41][j],
            9,
            8,
        )
        leg(R, r, "Right", -1, -0.165, 42, 0.092 if j < 3 else 0)
        leg(R, r, "Left", 1, 0.116, 33 if j < 3 else 0, 0.171 if j < 3 else 0.014)
        _arm(R, "Right", [-0.1, -0.21 - 0.25 * j, 1], [0.18, 0.06 - 0.17 * j, 1])
        _arm(R, "Left", [0.57, 0.14, -1], [0.25, -0.9, -0.15])
        _torso(R, [46, 68, 67, 57, 51, 43][j], 9, 8, nod=[22, 46, 57, 35, 28, 21][j])
        r[1] += (
            [0.01, 0.184, 0.138, 0.074, 0.029, 0.012][j]
            if up
            else [0.018, 0.31, 0.25, 0.147, -0.093][k - 1]
        )
        r[2] += (
            [-0.175, 0.005, 0.014, -0.04, -0.05, -0.072][j]
            if up
            else [0.012, 0.062, 0.105, 0.148, 0.115][k - 1]
        )
    if not up and 1 <= k <= 10:
        angle = -[0, 5, 39, 81, 138, 169, 180, 180, 180, 180, 180][k]
        R = rotate("y", angle) @ R
    return R, r


def pose(name, k, n, base):
    if name == "ThrowingNet":
        return _net(k)
    if name == "ThrowingApple":
        return _apple(k)
    if name == "SimulatingBeggar":
        return _beggar(5)
    if name == "TransitionWaitingUprightSimulatingBeggar":
        return _beggar(k)
    if name == "TransitionSimulatingBeggarWaitingUpright":
        return _beggar(5 - k)
    if name in ("Tying", "UnlockingDoor", "UnlockingTrap"):
        return _work(name, k)
    if name in (
        "TransitionClimbingWallUpWaitingCrouchedCrenel",
        "TransitionWaitingCrouchedClimbingWallDownCrenel",
    ):
        return _crenel("UpWaiting" in name, k)
    pair = _move(name, k, n)
    # Interpolating two boot rotations can push the sole under the floor.
    if pair is not None and name.startswith("Transition"):
        R, r = pair
        p = (fk(R, r)[:, :3, 3] - a.origin) / a.height
        sole = min(
            p[J[s + "Foot"], 1] + np.min(feet[s] @ R[J[s + "Foot"], 1])
            for s, h, _ in sides
        )
        r[1] -= min(0, sole)
    return pair

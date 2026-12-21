"""Marian's local poses. Rotations use the shared world-space skeleton."""

from common import J, a, feet, fk, idle, mix, np, rotate, sides
from crouch import creep, drop, kneel
from stride import _RUN, _STEPS, _arm, _plant, _torso


def stance(bored=False, breath=0):
    R, r = idle()
    r[:] = (0.014 if bored else -0.009, 0.557 + 0.003 * breath, -0.008)
    _torso(
        R,
        2 + breath,
        10 if bored else -8,
        -2 if bored else 1,
        6 if bored else -6,
        6 + 2 * breath,
    )
    R[a.hip] = rotate("y", -8 if bored else 6)
    if bored:
        # Hands clasped just below the belt.
        _arm(R, "Left", [0.02, -1, 0.27], [-0.85, -0.59, 0.48])
        _arm(R, "Right", [-0.04, -1, 0.24], [0.92, -0.63, 0.43])
    else:
        _arm(R, "Right", [-0.28, -1, 0.12], [0.09, -1, 0.55])
        _arm(R, "Left", [0.31, -1, 0.04], [-0.10, -1, 0.59])
    return _plant(
        R, r, {"Left": (0.056, 0.035, 0, 0, 8), "Right": (-0.060, -0.05, 0, 0, -12)}
    )


# Right foot passes beneath the hem at zero. The front fold is widest at
# frames 4-6 and 15-17. Both push-offs keep the ankle near the centre line.
_WALK = [
    (-0.032, 22, 0.036),
    (0.018, 12, 0.052),
    (0.085, 4, 0.038),
    (0.149, -7, 0.023),
    (0.182, -12, 0.01),
    (0.19, -12, 0),
    (0.19, -12, 0),
    (0.151, -3, 0),
    (0.114, 0, 0),
    (0.078, 0, 0),
    (0.043, 0, 0),
    (0.006, 0, 0),
    (-0.034, 0, 0),
    (-0.071, 2, 0),
    (-0.111, 5, 0),
    (-0.149, 13, 0),
    (-0.168, 25, 0),
    (-0.168, 25, 0),
    (-0.158, 35, 0.004),
    (-0.132, 37, 0.015),
    (-0.087, 30, 0.028),
]


def gait(f, mode="walk"):
    run = mode == "run"
    keys = _RUN if run else _WALK if mode == "walk" else _STEPS
    n = len(keys)
    f %= n
    # Repeated poses use the same positions and angles.
    if n == 21 and f in (6, 17):
        f -= 1
    t = f * 2 * np.pi / n
    swing, sway = np.sin(t), np.cos(t)
    R, r = idle()
    r[:] = (
        0.013 * sway,
        0.564 - 0.055 * swing**2 if run else 0.555 - 0.026 * swing**2,
        -0.043 if run else -0.008,
    )
    R[a.hip] = rotate("y", (15 if run else 8) * swing) @ rotate("z", -2 * sway)
    _torso(
        R,
        29 + 4 * swing**2 if run else 4 + 2 * swing**2,
        (-23 if run else -10) * swing,
        -2 * sway,
        -3 * swing,
        12 if run else 4,
    )
    goals = {}
    for s, h, _ in sides:
        z, p, lift = keys[(f + ((n + 1) // 2 if h > 0 else 0)) % n]
        goals[s] = (
            h * (0.053 if run else 0.04),
            z * 0.68 if run else z,
            p * 0.55 if run else p,
            lift * 0.53 if run else lift,
            h * 3,
        )
        drive = h * swing
        if run:
            _arm(
                R,
                s,
                [h * 0.23, -1, -0.48 + 0.85 * drive],
                [-h * (0.26 + 0.21 * drive), 0.17 + 0.56 * drive, 1],
            )
        else:
            _arm(
                R,
                s,
                [h * 0.34, -1, -0.04 + 0.29 * drive],
                [-0.045 * h, -1 + 0.23 * drive, 0.41 + 0.25 * drive],
            )
    return _plant(R, r, goals)


def brake(f):
    if f == 7:
        return stance()
    R, r = mix(
        gait([0, 2, 3, 4, 5, 6, 7][f], "run"),
        stance(),
        [0, 0.15, 0.22, 0.24, 0.31, 0.59, 0.79][f],
    )
    _torso(
        R,
        [29, 18, 4, -8, -6, 0, 3][f],
        [0, -14, -21, -27, -24, -17, -10][f],
        nod=[12, 10, 7, 3, 2, 4, 5][f],
    )
    return R, r


def low(f=None, breath=0):
    if f is None:
        R, r = kneel(0, breath)
        _arm(R, "Right", [-0.19, -1, -0.1], [0.12, -1, 0.42])
        _arm(R, "Left", [0.5, -1, -0.16], [-0.28, -0.48, 0.68])
    else:
        R, r = creep(f)
        for s, h, _ in sides:
            drive = h * np.cos(f * np.pi / 7)
            _arm(
                R,
                s,
                [0.48 * h, -1, -0.42 - 0.52 * drive],
                [-0.15 * h, -0.85 + 0.24 * drive, 0.67 + 0.35 * drive],
            )
    return R, r


def lower(f):
    if f == 0:
        return stance()
    if f == 4:
        return low()
    R, r = drop(f)
    _arm(R, "Right", [-0.22, -1, -0.09], [0.02, -1, 0.29])
    _arm(R, "Left", [0.22, -1, 0.13], [-0.17, -1, 0.41])
    return R, r


def listen(f):
    if not f:
        return stance()
    R, r = idle()
    r[:] = ([0, -0.013, -0.024, -0.032][f], [0.56, 0.533, 0.511, 0.486][f], -0.014)
    _torso(R, [0, 8, 16, 23][f], -13 * f, 3 * f, -20 * f, 5 * f)
    for k in ("neck", "Head", "head_end", "headfront"):
        R[J[k]] = rotate("z", -4 * f) @ R[J[k]]
    _arm(R, "Right", [-0.17, -1, 0.1], [0.28, -1, 0.36])
    # Lift the left elbow first, then cup the hand around the hood.
    _arm(
        R,
        "Left",
        *[
            ([0.33, -0.74, 0.61], [0.06, -0.32, 1]),
            ([0.08, -0.41, 0.84], [-0.32, 0.37, 0.69]),
            ([-0.06, -0.50, 0.81], [-0.33, 0.96, -0.36]),
        ][f - 1],
    )
    return _plant(
        R,
        r,
        {
            "Left": (0.058, 0.034 + 0.048 * f, 0, 0, 3),
            "Right": (-0.066, -0.062, 6 * f, 0, -21),
        },
    )


def heal(f):
    if f in (0, 8):
        return stance()
    R, r = stance()
    _torso(
        R, [0, 8, 17, 26, 23, 15, 12, 7][f], [-8, -5, 4, 12, 16, 7, 1, -5][f], -1, 0, 18
    )
    _arm(R, "Left", [0.38, -1, 0.32], [-0.08, -1, 0.62])
    _arm(
        R,
        "Right",
        *[
            ([-0.16, -1, 0.1], [0.62, -0.69, 0.55]),
            ([-0.13, -1, 0.25], [0.9, 0.13, 0.53]),
            ([-0.08, -0.32, 0.85], [0.51, 0.79, 0.19]),
            ([0.23, -0.32, 0.94], [0.56, 0.54, 0.75]),
            ([0.06, -0.45, 0.9], [0.16, -0.28, 1]),
            ([-0.11, -0.62, 0.8], [0.08, -0.23, 1]),
            ([-0.12, -1, 0.21], [0.33, -1, 0.7]),
        ][f - 1],
    )
    return R, r


def wake(f):
    # Descend, take a vial from the belt, tip it forward, then withdraw.
    f = f if f <= 13 else 27 - f if f <= 24 else 28 - f
    if f < 3:
        return lower(f + 1)
    R, r = low()
    u = np.clip((f - 4) / 5.0, 0, 1)
    tip = np.clip((f - 9) / 4.0, 0, 1)
    _torso(R, 53 + 7 * u, 9 + 14 * u, 8, 7, 33)
    _arm(
        R,
        "Right",
        [-0.26 + 0.73 * u, -1, -0.53 + 0.99 * u],
        [0.64 * (1 - u), 0.15 + 0.22 * tip - 0.77 * (1 - u), 0.4 + 0.6 * u],
    )
    R[J["RightHand"]] = rotate("x", 62 * tip) @ R[J["RightForeArm"]]
    return R, r


def eat(f):
    f = [0, 1, 2, 3, 4, 5, 3, 2, 1][f]
    if f == 0:
        return stance(True)
    R, r = stance(True)
    _torso(R, 3, 8, -2, 4, [4, 6, 9, 10, 5, -11][f])
    _arm(R, "Left", [0.17, -1, 0.02], [-0.09, -1, 0.3])
    _arm(
        R,
        "Right",
        *[
            ([-0.1, -1, 0.23], [0.81, -0.49, 0.71]),
            ([-0.08, -1, 0.31], [0.82, -0.1, 0.68]),
            ([-0.01, -0.81, 0.49], [0.71, 0.66, 0.42]),
            ([0.11, -0.38, 0.82], [0.52, 0.88, -0.08]),
            ([0.22, -0.13, 0.91], [0.53, 0.85, -0.27]),
        ][f - 1],
    )
    return R, r


def _frame(name, k, n):
    breath = 0.5 - 0.5 * np.cos(2 * np.pi * k / n)
    # These three action names share the same six standing poses.
    if name in ("WaitingUpright", "Weeping", "Pointing"):
        return stance(False, breath)
    if name in ("WaitingUprightBored", "WaitingUprightBoredRandom"):
        return stance(True, breath)
    if name == "WalkingUpright":
        return gait(k)
    if name == "WalkingStairs":
        return gait(k, "stairs")
    if name == "Turning":
        return gait([0, 2, 3, 4, 6, 8, 9, 10][k], "stairs")
    if name == "RunningUpright":
        return gait(k, "run")
    if name == "WaitingCrouched":
        return low(breath=breath)
    if name == "WalkingCrouched":
        return low(k)
    if name == "Listening":
        return listen(3)
    if name == "Healing":
        return heal(k)
    if name == "WakingUp":
        return wake(k)
    if name == "Eating":
        return eat(k)
    if name == "BeingTied":
        R, r = stance(True)
        floor = rotate("x", -90)
        return floor @ R, np.array([0, 0.105, 0])
    if name == "SearchingCrouched":
        R, r = low()
        _arm(
            R,
            "Right",
            [-0.19, -1, -0.12 + 0.78 * breath],
            [0.24, -1, 0.44 + 0.72 * breath],
        )
        return R, r
    if not name.startswith("Transition"):
        return None
    t = k / max(1, n - 1)
    transition = name[len("Transition") :]
    if transition == "WaitingUprightListening":
        return listen(k)
    if transition == "ListeningWaitingUpright":
        return listen(3 - k)
    if transition == "WaitingUprightBoredWaitingUpright":
        return mix(stance(True), stance(), t)
    if transition == "WaitingUprightWaitingUprightBored":
        return mix(stance(), stance(True), t)
    if transition == "WaitingUprightWalkingUpright":
        return mix(stance(), gait(0), 0.46 + 0.47 * t)
    if transition == "WalkingUprightWaitingUpright":
        return mix(gait(0), stance(), 0.48 + 0.52 * t)
    if transition == "RunningUprightWaitingUpright":
        return brake(k)
    if transition == "WaitingUprightRunningUpright":
        return mix(stance(), gait(0, "run"), t)
    if transition == "WalkingUprightRunningUpright":
        return mix(gait(0), gait(0, "run"), t)
    if transition == "RunningUprightWalkingUpright":
        return mix(brake([1, 3, 5, 6, 7][k]), gait(0), t)
    if transition == "CrouchingDown":
        return lower(k + 1)
    if transition == "CrouchingUp":
        return lower(3 - k)
    if transition == "WaitingCrouchedWalkingCrouched":
        return mix(low(), low(0), 0.5 + 0.5 * t)
    if transition == "WalkingCrouchedWaitingCrouched":
        return mix(low(0), low(), 0.5 + 0.5 * t)
    if transition == "WalkingUprightWalkingCrouched":
        if k == 0:
            return gait(0)
        return lower(k - 1) if k < 5 else low(0)
    if transition == "WalkingCrouchedWalkingUpright":
        return _frame("TransitionWalkingUprightWalkingCrouched", 5 - k, 6)
    if transition == "RunningUprightWalkingCrouched":
        if k < 7:
            return brake(k)
        return lower(k - 6) if k < 10 else low(0)
    if transition == "WalkingCrouchedRunningUpright":
        if k == 0:
            return low(0)
        if k < 4:
            return lower(4 - k)
        return mix(stance(), gait(0, "run"), (k - 4) / 3)
    return None


def pose(name, k, n, base):
    pair = _frame(name, k, n)
    if pair is None:
        return None
    R, r = pair
    if name.startswith("Transition"):
        M = fk(R, r)
        floor = min(
            (M[J[s + "Foot"], 1, 3] - a.origin[1]) / a.height
            + (feet[s] @ R[J[s + "Foot"], 1]).min()
            for s, _, _ in sides
        )
        r[1] -= min(0, floor)
    return R, r

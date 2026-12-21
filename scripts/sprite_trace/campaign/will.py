"""Will Scarlet. Absolute bind offsets, with separate handle and chain directions."""

from climb import air, ledge
from common import a, idle, mix, np, rotate, sides, unit, walk
from crouch import kneel
from stride import _arm, _cycle, _plant, _torso


def _carry(R, drive=0, run=False):
    # Tuck the left fist inside the elbow and across the belt.
    _arm(
        R,
        "Left",
        [0.47, -1, -0.22 + 0.48 * drive],
        [-0.87, -0.47 + 0.24 * drive, 0.68 + 0.13 * run],
    )


def _stand(bored=0, breath=0, gesture=0):
    R, r = idle()
    r[:] = [0.009 * bored, 0.548 + 0.003 * breath, -0.006]
    _torso(
        R, 6 + breath, -9 - 5 * bored, 1.3 * bored, -5 - 12 * gesture, 5 + 7 * gesture
    )
    _carry(R)
    if bored:
        _arm(
            R,
            "Right",
            [-0.94, -1, -0.24 + 0.85 * gesture],
            [0.84, -0.25 + 1.6 * gesture, 0.72 - 0.33 * gesture],
        )
    else:
        _arm(R, "Right", [-0.23, -1, -0.23], [0.04, -1, 0.37 + 0.05 * breath])
    return _plant(
        R, r, {"Left": (0.106, 0.066, 0, 0, 13), "Right": (-0.115, -0.072, 0, 0, -13)}
    )


def _travel(t, run=False):
    f = t * 16
    u = 2 * np.pi * t
    drive = np.sin(u)
    if run:
        R, r = mix(_cycle(int(f) % 16, True), _cycle((int(f) + 1) % 16, True), f % 1)
        _torso(R, 24 + 2 * np.sin(2 * u), -21 * drive, -3 * np.cos(u), -7 * drive, 14)
        _arm(
            R,
            "Right",
            [-0.25, -1, -0.47 - 0.95 * drive],
            [0.06 - 0.18 * drive, -0.21 - 0.48 * drive, 1],
        )
    else:
        R, r = walk(t)
        _torso(
            R, 8 - 1.6 * np.cos(2 * u), -8 - 10 * drive, -2 * np.cos(u), -3 * drive, 6
        )
        _arm(
            R,
            "Right",
            [-0.26, -1, -0.20 - 0.38 * drive],
            [0.02, -1, 0.37 - 0.35 * drive],
        )
    _carry(R, drive, run)
    return R, r


def _stance(yaw, lean, height=0.47, shift=0, step=None):
    R, r = idle()
    r[:] = [0, height, shift]
    R[a.hip] = rotate("y", -0.32 * 35 + 0.22 * yaw)
    _torso(R, lean, yaw, 0, yaw * 0.17, lean * 0.41)
    goals = {}
    for s, h, _ in sides:
        x, z, lift = h * 0.119, h * 0.143, 0
        if step:
            name, t = step
            angle = 2 * np.pi * t
            lateral = "Strafing" in name
            direction = -1 if "Backwards" in name or "Right" in name else 1
            delta = direction * h * 0.095 * np.cos(angle)
            if lateral:
                x += delta
            else:
                z += delta
            lift = max(0, -h * np.sin(angle)) * 0.065
        goals[s] = (x, z, 0, lift, 9 if h == 1 else -35)
    return _plant(R, r, goals)


# Each key includes chest yaw and lean, upper/lower right arm directions,
# handle and loose chain. The chain trails the club on a reversal.
_keys = {
    "G": (
        -48,
        24,
        (-0.45, -1, -0.83),
        (0.25, -0.53, 0.84),
        (-0.58, 0.42, -0.8),
        (0, -1, 0),
    ),
    "A": (
        -20,
        25,
        (-0.87, -1, -0.36),
        (0.12, -0.75, 0.9),
        (-0.9, 0.27, -0.28),
        (-0.56, -0.92, -0.27),
    ),
    "B": (
        9,
        24,
        (-0.14, -1, 0.47),
        (0.47, 0.15, 1),
        (-0.93, -0.45, 0.54),
        (-0.85, -0.59, -0.23),
    ),
    "C": (42, 19, (0.24, -0.63, 1), (0.42, 0.54, 1), (0.15, 0.06, 1), (0.03, 0.13, 1)),
    "D": (
        70,
        23,
        (0.56, -0.59, 0.77),
        (0.91, 0.03, 0.77),
        (0.76, 0.11, 0.73),
        (0.91, -0.22, 0.47),
    ),
    "E": (
        11,
        28,
        (-0.45, -1, 0.44),
        (0.04, -0.31, 1),
        (-0.16, -0.58, 0.93),
        (-0.28, -0.73, 0.91),
    ),
    "F": (
        -18,
        20,
        (-0.7, -1, 0.32),
        (0.03, -0.57, 0.96),
        (-0.88, -0.27, 0.53),
        (0.26, -0.64, 0.8),
    ),
    "H": (
        -32,
        15,
        (-0.92, 0.17, -0.55),
        (-0.28, 0.97, -0.15),
        (0.39, 0.8, -0.52),
        (-0.98, 0.17, -0.3),
    ),
    "I": (
        -9,
        8,
        (-0.51, 0.85, -0.65),
        (0.44, 0.91, -0.2),
        (0.84, -0.16, -0.73),
        (0.27, 0.96, -0.24),
    ),
    "J": (
        27,
        12,
        (0.13, 0.53, 0.91),
        (0.36, 0.34, 1),
        (0.7, 0.74, -0.08),
        (0.81, -0.43, 0.34),
    ),
    "K": (
        42,
        21,
        (0.08, -0.36, 1),
        (0.48, -0.17, 1),
        (0.78, -0.31, 0.91),
        (0.33, 0.47, 0.86),
    ),
    "L": (
        21,
        32,
        (-0.21, -0.74, 0.79),
        (0.34, -0.94, 0.72),
        (-0.05, -0.33, 1),
        (-0.06, -0.6, 0.89),
    ),
    "M": (
        -23,
        16,
        (-1, -0.61, -0.3),
        (-0.94, -0.49, 0.45),
        (-0.78, -0.3, 0.57),
        (-0.94, -0.61, 0.12),
    ),
    "N": (
        -24,
        17,
        (-0.96, 0.21, -0.46),
        (-0.76, 0.66, 0.23),
        (-0.52, 0.47, -0.74),
        (-0.5, -0.35, -0.84),
    ),
    "P": (
        5,
        16,
        (-0.86, -0.87, 0.13),
        (0.23, 0.44, 1),
        (1, 0.11, 0.04),
        (1, -0.11, 0.1),
    ),
    "Q": (
        26,
        21,
        (-0.97, -0.71, 0.12),
        (0.25, 0.55, 1),
        (0.94, 0.21, -0.5),
        (0.92, -0.18, 0.06),
    ),
    "R": (
        -19,
        22,
        (-0.78, -0.83, 0.23),
        (0.16, 0.33, 1),
        (0.86, 0.06, 0.37),
        (0.98, 0.17, 0.22),
    ),
    "S": (
        -23,
        6,
        (-0.8, 0.29, -0.74),
        (0.15, 0.89, -0.53),
        (-0.4, 0.51, -0.82),
        (-0.5, -0.46, -0.84),
    ),
    "T": (
        51,
        46,
        (0.22, -1, 0.85),
        (0.3, -0.67, 1),
        (0.16, -0.02, 1),
        (0.17, -0.27, 0.93),
    ),
    "U": (
        -31,
        12,
        (-0.7, -0.85, -0.36),
        (-0.36, 0.27, 0.87),
        (-0.84, 0.51, -0.07),
        (0.6, 0.81, 0.2),
    ),
}
_paths = {
    "Provoking": "GAMUAG",
    "StrikingRightSmalltalk": "GABCCE",
    "StrikingLeftSmalltalk": "GHIKKA",
    "ParryingRightSmalltalk": "GMPQQA",
    "ParryingLeftSmalltalk": "GMBRRA",
    "StrikingStraightSword": "GACCE",
    "StrikingStraightStrongSword": "GABCCE",
    "StrikingRightSword": "GABCDEF",
    "StrikingLeftSword": "GHIJKEN",
    "StrikingRoundRightSword": "GABCJISNMEFAG",
    "StrikingRoundLeftSword": "GHJKMNISJEFG",
    "StrikingSemiroundRightSword": "GAKJISNMAG",
    "StrikingSemiroundLeftSword": "GHJKMNISFG",
    "ExecutingSword": "GABKJISSTTLAG",
    "StrikingDownSword": "GHIJKTLF",
    "TransitionWaitingSwordParryingSword": "GAP",
    "TransitionParryingSwordWaitingSword": "PAG",
    "ParryingSword": "P",
    "ParryingLowSword": "PRMHNAG",
}
for _name in ("Striking", "Parrying"):
    for _side in ("Right", "Left"):
        _paths[_name + "Low" + _side + "Smalltalk"] = _paths[
            _name + _side + "Smalltalk"
        ]
_steps = ("Walking", "WalkingBackwards", "StrafingLeft", "StrafingRight")


def _combat(key, low=0, step=None):
    yaw, lean, u, v, _, _ = _keys[key]
    p = _stance(
        yaw,
        lean + 22 * low,
        0.48 - 0.075 * low - 0.025 * (key in "BLET"),
        0.04 * (key in "CDKLT"),
        step,
    )
    R = p[0]
    _arm(R, "Right", rotate("x", 22 * low) @ u, rotate("x", 29 * low) @ v)
    if key in "PQR":
        _arm(R, "Left", [0.59, -0.79, 0.61], [-0.8, 0.54, 1])
    elif key in "BCDELT":
        _arm(R, "Left", [0.87, 0.01, -0.66], [0.67, -0.37, 0.6])
    else:
        _arm(R, "Left", [0.32, -0.64, 0.78], [-0.4, -0.54, 0.87])
    return p


def _transfer(t):
    if t < 0.32:
        p = mix(_stand(), _stance(-17, 14, 0.507), t / 0.32)
        _carry(p[0])
        _arm(
            p[0],
            "Right",
            [-0.38, -1, 0.02],
            [0.13 + 2 * t, -1 + 2.6 * t, 0.46 + 1.6 * t],
        )
        return p
    if t < 0.7:
        p = _stance(
            -21 - 50 * (t - 0.32), 17 + 20 * (t - 0.32), 0.501 - 0.06 * (t - 0.32)
        )
        _arm(
            p[0],
            "Right",
            [-0.43, -1, -0.9 * (t - 0.32)],
            [0.8 - 3 * (t - 0.32), -0.26, 0.81],
        )
        _arm(
            p[0], "Left", [0.31, -0.82, 0.38], [-0.95 + 1.45 * (t - 0.32), -0.33, 0.71]
        )
        return p
    return mix(_transfer(0.699), _combat("G"), (t - 0.7) / 0.3)


def _shield(step=None, lift=0):
    p = _stance(-40 + 28 * lift, 31 - 24 * lift, 0.418 - 0.018 * lift, 0.024, step)
    _arm(
        p[0],
        "Left",
        [0.17, 0.06 + 0.83 * lift, 1],
        [-0.58, 0.54 + 0.68 * lift, 1 - 1.26 * lift],
    )
    _arm(p[0], "Right", [-0.63, -1, -0.15], [0.4, -0.35, 1])
    return p


def _special(name, k, n):
    if name == "ThrowingStone":
        # The right arm winds back, snaps forward and settles. Left hand
        # keeps the handle pointed up and away from the casting arm.
        f = min(k, n - k)
        turn = [-9, 9, 38, 53, 62, 70, 78][f]
        p = _stance(turn, 6 + f * 2, 0.548 - 0.009 * f)
        _arm(
            p[0],
            "Right",
            *[
                ((-0.23, -1, -0.23), (0.04, -1, 0.37)),
                ((-0.6, -1, 0.11), (0.81, -0.19, 0.8)),
                ((-0.17, -1, 0.25), (0.7, 0.19, 1)),
                ((0.05, -0.8, 0.51), (0.77, 0.21, 0.9)),
                ((0.4, -0.78, 0.53), (0.71, 0.32, 1)),
                ((0.7, -0.34, 0.72), (0.61, 0.71, 0.75)),
                ((0.94, -0.09, 0.72), (0.59, 0.19, 0.96)),
            ][f],
        )
        _carry(p[0], 0.17 * f)
        return p
    if name == "Strangling":
        f = min(k, n - 1 - k)
        if f == 0:
            return _stand(1)
        p = _stance([0, 5, 13, 26, 43, 59, 61][f], 10 + 2 * f, 0.521 - f * 0.007)
        _arm(
            p[0],
            "Right",
            [-0.72 + 0.21 * f, -0.84 + 0.13 * f, 0.76],
            [0.41, 0.63 + f * 0.08, 0.8],
        )
        _arm(p[0], "Left", [0.68, -0.54 + 0.14 * f, 0.61], [-0.9, 0.45, 0.75])
        return p
    if name == "RaisingToStrangle":
        f = [0, 0.18, 0.6, 0.87, 1, 0.76, 0.35, 0][k]
        p = _stance(16 * f, 8 + 46 * f, 0.53 - 0.213 * f)
        _carry(p[0])
        _arm(p[0], "Right", [-0.36, -1, 0.25], [0.38, -1, 0.51])
        return p
    if name.endswith("Crenel"):
        # Vault with one leg trailing, then turn into the landing.
        down = "WallDown" in name
        f = n - 1 - k if down else k
        if f <= 2:
            p = ledge(f)
        elif f <= 5:
            p = air(
                0.65,
                -0.13,
                18 + 6 * (f - 3),
                -16,
                (89, -15, 5),
                (21, -24, 36),
                (20, 69),
                (21, 88),
            )
        elif f <= 8:
            p = air(
                0.44 - 0.032 * (f - 6),
                -0.08,
                56,
                22,
                (103, -29, 14),
                (58, -61, 47),
                (-8, 45),
                (66 - 9 * (f - 6), 89 - 15 * (f - 6)),
            )
        else:
            p = kneel()
        turn = rotate(
            "y",
            (
                [180, 180, 180, 168, 136, 115, 91, 62, 26, 10, 0, 0]
                if down
                else [0, 0, 0, 23, 52, 79, 85, 58, 27, 6, 0]
            )[f],
        )
        return turn @ p[0], p[1]


def pose(name, k, n, base):
    t = k / n
    w = k / max(n - 1, 1)
    if name.startswith("WaitingUpright"):
        bored = "Bored" in name
        return _stand(
            bored,
            np.sin(2 * np.pi * t),
            np.sin(np.pi * w) ** 2 if "Random" in name else 0,
        )
    if name == "WalkingUpright":
        return _travel(t)
    if name == "RunningUpright":
        return _travel(t, True)
    if (
        name in ("WalkingStairs", "Turning", "WalkingCrouched", "WaitingCrouched")
        and base is not None
    ):
        R, r = base[:2]
        R = R.copy()
        _carry(R, 0.57 * np.sin(2 * np.pi * t))
        return R, r.copy()
    if name.startswith("Transition") and "Upright" in name:
        modes = {
            "WaitingUprightBored": lambda: _stand(1),
            "WaitingUpright": _stand,
            "WalkingUpright": lambda: _travel(t * 0.5),
            "RunningUpright": lambda: _travel(t * 0.5, True),
        }
        for src, a0 in modes.items():
            for dst, a1 in modes.items():
                if name == "Transition" + src + dst:
                    return mix(a0(), a1(), (k + 1) / n)
    if name in _paths:
        low = (
            float("Low" in name) * [0, 0.38, 0.76, 1, 1, 0.46, 0][k]
            if "Low" in name
            else 0
        )
        return _combat(_paths[name][k], low)
    if name in ("TransitionRaisingSword", "TransitionLoweringSword"):
        return _transfer(w if "Raising" in name else 1 - w)
    if name == "WaitingSword" or name in [s + "Sword" for s in _steps]:
        p = _combat("G", step=None if name == "WaitingSword" else (name, t))
        p[1][1] += 0.003 * np.sin(2 * np.pi * t)
        return p
    if name == "BeingWeakSword":
        return mix(_combat("G"), _combat("A", 1), 0.7 * np.sin(np.pi * w))
    if name in ("RaisingShield", "LoweringShield"):
        return mix(_stand(), _shield(), w if name == "RaisingShield" else 1 - w)
    if name == "WaitingShield":
        return _shield()
    if name == "ParryingShield":
        return _shield(lift=[0.18, 0.27, 0.39, 0.78, 1, 0.43][k])
    if name in [s + "Shield" for s in _steps]:
        return _shield((name, t))
    return _special(name, k, n)


def flail(name, k, n):
    """Hand, shaft from hand to eye, chain from eye to ball."""

    def vec(x):
        return unit(np.array(x, float))

    u = 2 * np.pi * k / n
    speed = 1 if "Running" in name else 0.3 if "Walking" in name else 0.04
    swing = np.sin(u)
    held = (0.81, 0.61 - 0.25 * speed * swing, -0.33)
    chain = (0.13 * speed * np.cos(u), -1, 0.87 * speed * np.sin(u - 0.66))
    if name in ("TransitionRaisingSword", "TransitionLoweringSword"):
        f = k if "Raising" in name else [8, 6, 4, 3, 2, 1, 0][k]
        h = [
            held,
            (0.78, 0.63, -0.16),
            (0.96, 0.24, 0.14),
            (0.45, -0.47, 0.86),
            (-0.58, 0.48, 0.6),
            (-0.41, 0.91, -0.36),
            (-0.57, 0.72, -0.63),
            (-0.58, 0.51, -0.76),
            _keys["G"][4],
        ][f]
        c = [
            chain,
            chain,
            (0.25, -0.87, 0.36),
            (0.64, -0.71, 0.6),
            (-0.24, -1, 0.43),
            (-0.29, -0.47, -0.82),
            (0.16, -0.44, -0.83),
            (0.07, -1, -0.25),
            chain,
        ][f]
        return ("Left" if f < 2 else "Right"), vec(h), vec(c)
    if name in _paths or name.endswith("Sword"):
        key = _paths[name][k] if name in _paths else "G"
        h, c = _keys[key][-2:]
        tilt = (
            rotate("x", 19 * np.sin(np.pi * k / (n - 1)))
            if "Low" in name
            else np.eye(3)
        )
        return "Right", tilt @ vec(h), tilt @ vec(c)
    if name.endswith("Shield"):
        return "Right", vec((0.38, 0.29, -0.91)), vec(chain)
    if name == "ThrowingStone":
        held = (0.32, 0.93, 0.1)
    if name == "Strangling":
        held = (-0.1, -0.95, 0.26)
    return "Left", vec(held), vec(chain)

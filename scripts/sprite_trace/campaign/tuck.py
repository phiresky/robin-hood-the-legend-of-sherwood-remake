"""Friar Tuck's robe, stance, gait and gestures on the shared motion rig."""

import crouch
import fall
import stride
from common import J, a, align, bind, idle, mix, norm, np, rotate, sides, unit, walk


def _arm(R, side, angles):
    # Sagittal swing followed by lateral spread, keeping elbow roll even
    # when the friar raises his wrist above the crown of the head.
    h = 1 if side == "Left" else -1
    swing, out, reach, inward = angles
    for b, c, pitch, spread in [
        ("Arm", "ForeArm", swing, out),
        ("ForeArm", "Hand", reach, -inward),
    ]:
        i, j = J[side + b], J[side + c]
        R[i] = rotate("x", -pitch) @ align(bind[j] - bind[i], [h * spread, -1, 0])
    R[J[side + "Hand"]] = R[J[side + "ForeArm"]]


def _arms(R, right, left=None):
    _arm(R, "Right", right)
    _arm(R, "Left", right if left is None else left)


def _wide(pair):
    # On shared actions only move elbows that would pass through the robe.
    # Preserve the wrist target as closely as the forearm length permits.
    R, r = pair
    R, r = R.copy(), r.copy()
    for side, h, _ in sides:
        i, j, k = [J[side + s] for s in ("Arm", "ForeArm", "Hand")]
        upper = R[i] @ (bind[j] - bind[i])
        lower = R[j] @ (bind[k] - bind[j])
        chest = R[J["Spine"]]
        local = chest.T @ unit(upper)
        target = 0.53 * np.clip(-local[1] * 1.3, 0, 1)
        if local[0] * h >= target or target < 0.04:
            continue
        adjusted = local.copy()
        adjusted[0] = h * target
        altered = norm(upper) * unit(chest @ adjusted)
        R[i] = align(upper, altered) @ R[i]
        delta = align(lower, lower + 0.8 * (upper - altered))
        R[j] = delta @ R[j]
        R[k] = delta @ R[k]
    return R, r


_REST = (0, 0.87, 13, -0.31)
_BELLY = (36, 0.55, 94, 1.26)
_FOLDED = (67, 0.17, 112, 1.61)


def _stand(lean=-5, twist=0, nod=3, roll=0, look=0, bend=0):
    R, r = idle()
    r[:] = [0, 0.557 - bend, -0.018 - 0.55 * bend]
    stride._torso(R, lean, twist, roll, look, nod)
    _arms(R, _REST)
    return stride._plant(
        R, r, {"Right": (-0.116, -0.005, 0, 0, -18), "Left": (0.116, 0.011, 0, 0, 18)}
    )


def _wait(k):
    breath = np.cos(k * np.pi / 3)
    R, r = _stand(-5 + breath, 0, 3 - 1.6 * breath)
    _arms(R, (1, 0.86 + 0.032 * breath, 13 + 2 * breath, -0.31))
    return R, r


def _bored(k):
    # Seven distinct hand positions in an asymmetric 25-frame belly pat.
    v = [0, -1, 0, 1, 2, -1, 0, 1, 2, 3, 4, 3, 2, 1, 2, 3, 4, 3, 2, 1, 2, 3, 4, 3, 2][k]
    R, r = _stand(-6 - 0.42 * v, 0, 4 + 0.6 * v)
    _arms(R, (35 + 2 * v, 0.59 - 0.017 * v, 94 - 2.7 * v, 1.01 + 0.12 * v))
    return R, r


def _gait(name, k, n):
    run = name == "RunningUpright"
    if run:
        R, r = stride._cycle(k, True)
        wave = np.sin(2 * np.pi * k / n)
        lean = 9 + 2 * wave**2
    else:
        # Left heel plants at 0 and 1, right at 11 and 12. On stairs
        # and turns the same lead foot takes a shorter step.
        if name == "WalkingUpright":
            tick = [
                16,
                16,
                17,
                18,
                19,
                20,
                21,
                0,
                1,
                2,
                4,
                5,
                5,
                6,
                7,
                8,
                9,
                10,
                11,
                12,
                13,
                15,
            ][k]
            R, r = walk(tick / 22)
            wave = np.sin(np.pi * tick / 11)
        else:
            tick = (
                [9, 10, 11, 0, 1, 2, 3, 4, 5, 6, 7, 8]
                if name == "WalkingStairs"
                else [9, 11, 1, 2, 3, 5, 7, 8]
            )[k]
            R, r = stride._cycle(tick)
            wave = np.sin(np.pi * tick / 6)
        lean = -4 + wave**2
    r[0] = -0.019 * wave
    stride._torso(
        R, lean, (-24 if run else -16) * wave, 4 * wave, -4 * wave, lean * 0.42 + 5
    )
    for side, h, _ in sides:
        drive = h * wave
        if run:
            arm = (
                21 + 37 * drive,
                0.87 - 0.16 * drive,
                89 + 20 * drive,
                0.62 + 0.45 * drive,
            )
        else:
            arm = (3 + 28 * drive, 1.45, 25 + 23 * drive, -0.17 + 0.09 * drive)
        _arm(R, side, arm)
    return R, r


def _low(k=None):
    if k is None:
        R, r = crouch.kneel()
        stride._torso(R, 40, 9, 8, 0, 14)
        _arms(R, (3, 0.9, 28, -0.16), (38, 0.41, 85, 1.58))
    else:
        # The trailing sandal folds beneath the hem as the knee advances.
        R, r = crouch.creep(round(k * 14 / 13))
        wave = np.sin((k - 1) * 2 * np.pi / 13)
        stride._torso(R, 42 + 6 * wave**2, -16 * wave, 6 * wave, -3 * wave, 14)
        for side, h, _ in sides:
            _arm(R, side, (-8 + 39 * h * wave, 0.9, 34 + 30 * h * wave, -0.12))
    return R, r


def _transition(name, k, n):
    t = k / (n - 1)
    if name in (
        "WaitingUprightBoredWaitingUpright",
        "WaitingUprightWaitingUprightBored",
    ):
        return mix(
            _wait(0), _bored(0), 1 - t if name.startswith("WaitingUprightBored") else t
        )
    if name in ("CrouchingDown", "CrouchingUp"):
        u = [0, 0.34, 0.68, 1, 1][k if name == "CrouchingDown" else 4 - k]
        return mix(_wait(0), _low(), u)
    if name in ("WaitingCrouchedWalkingCrouched", "WalkingCrouchedWaitingCrouched"):
        return mix(_low(), _low(0), t if name.startswith("Waiting") else 1 - t)
    if name in ("WaitingUprightWalkingUpright", "WalkingUprightWaitingUpright"):
        return mix(
            _wait(0),
            _gait("WalkingUpright", 0, 22),
            0.55 + 0.45 * t if name.startswith("Waiting") else 0.45 * (1 - t),
        )
    if name in ("WaitingUprightRunningUpright", "WalkingUprightRunningUpright"):
        start = (
            _wait(0) if name.startswith("Waiting") else _gait("WalkingUpright", 0, 22)
        )
        return mix(start, _gait("RunningUpright", k, 16), 0.56 + 0.4 * t)
    if name in ("RunningUprightWaitingUpright", "RunningUprightWalkingUpright"):
        end = (
            _wait(0)
            if name.endswith("WaitingUpright")
            else _gait("WalkingUpright", 11, 22)
        )
        return mix(_gait("RunningUpright", [1, 3, 4, 5, 6, 7, 8][k], 16), end, t * t)
    for lead, length in [("WalkingUpright", 22), ("RunningUpright", 16)]:
        if name in (lead + "WalkingCrouched", "WalkingCrouched" + lead):
            u = t if name.startswith(lead) else 1 - t
            return mix(_gait(lead, 0, length), _low(0), u)
    return None


def _eat(k):
    # Gather the food, hold it across the mouth and toss the bone left.
    if k == 17:
        return _wait(0)
    if k <= 4:
        R, r = _stand([-6, 0, 2, 4, 2][k], [0, 9, 18, 24, 17][k], 6)
        _arms(
            R,
            [_BELLY, _FOLDED, (22, 0.56, 55, 0.44), _FOLDED, (83, 0.15, 120, 1.12)][k],
            [_BELLY, _FOLDED, (21, 0.7, 36, 0.12), (52, 0.24, 100, 1.54), _FOLDED][k],
        )
    elif k <= 10:
        bite = [0, 1, 0.4, 1, 0.5, 1][k - 5]
        R, r = _stand(-8, 0, -12 + 10 * bite)
        _arms(R, (99 + 3 * bite, 0.23, 145 + 8 * bite, 1.08))
    else:
        R, r = _stand(
            -5,
            [3, 7, 14, 18, 8, 4][k - 11],
            [-1, -5, -9, -11, -7, 0][k - 11],
            [0, 2, 5, 6, 3, 0][k - 11],
            [0, 12, 22, 32, 28, 12][k - 11],
        )
        _arms(
            R,
            [_FOLDED, _BELLY, _BELLY, _BELLY, (24, 0.81, 64, 0.55), _REST][k - 11],
            [
                _FOLDED,
                (82, 0.34, 112, -0.21),
                (118, 1.7, 160, -0.9),
                (141, 1.1, 194, -0.81),
                (91, 1.5, 145, -0.31),
                (32, 1, 74, 0.4),
            ][k - 11],
        )
    return R, r


def _work(name, k):
    if name == "UnlockingDoor":
        t = min(k, 14 - k)
        if t < 2:
            return mix(_wait(0), _stand_with_hands(), t * 0.66)
        turn = 0 if t < 4 else [0, 1, 0.4, -1, 0, 1, 0.3][k - 4]
        R, r = _stand(33 if t == 2 else 52, 4 * turn, 22, 1.7 * turn, bend=0.024)
        _arms(
            R,
            (40, 0.38, 96, 1.26) if t == 2 else (43, 0.16, 118 + 13 * turn, 1.24),
            (54, 0.23, 130, 0.96) if t == 2 else (57, 0.18, 155 - 7 * turn, 0.97),
        )
        return R, r
    # Placing ale and opening a trap share the same bent reach.
    if name == "Tying":
        stage = [0, 1, 3, 5, 5, 5, 5, 5, 5, 5, 4, 0][k]
    elif name == "DroppingAle":
        stage = [0, 1, 2, 3, 4, 5, 5, 6, 4, 1, 0][k]
    else:
        stage = [0, 1, 4, 5, 5, 6, 5, 6, 4, 1, 0][k]
    if stage == 0:
        return _wait(0)
    if stage == 1:
        return mix(_wait(0), _stand_with_hands(), 0.6)
    if stage < 4:
        R, r = _stand(5 if stage == 2 else 15, 8, 9)
        _arms(R, _FOLDED, (64, 0.11, 115 if stage == 2 else 152, 0.83))
        return R, r
    if stage == 4:
        R, r = _stand(42, 8, 29, bend=0.043)
        _arms(R, (39, 0.31, 65, 1.1), (43, 0.43, 94, -0.49))
        return R, r
    R, r = _stand(92 if stage == 5 else 76, 3, 65, bend=0.168 if stage == 5 else 0.128)
    R[a.hip] = rotate("x", 53)
    # Refit legs for the tilted pelvis so both sandals stay on the ground.
    stride._plant(
        R, r, {"Right": (-0.116, -0.005, 0, 0, -18), "Left": (0.116, 0.011, 0, 0, 18)}
    )
    if name == "Tying":
        left = [
            (10, 0.25, 32, 1.17),
            (22, 0.65, 48, -0.4),
            (108, 0.76, 174, -0.42),
            (51, 0.61, 86, -0.32),
            (22, 0.11, 43, 0.75),
            (11, 0.19, 32, 1.26),
            (24, 0.33, 46, 1.41),
        ][k - 3]
        _arms(R, (12, 0.13, 26 + 0.9 * k, 0.73), left)
    else:
        _arms(
            R,
            (9, 0.08, 18, 0.66) if stage == 5 else (21, 0.12, 37, 0.67),
            (11, 1.22, 46, -0.42) if stage == 5 else (15, 0.71, 30, -0.24),
        )
    return R, r


def _stand_with_hands():
    R, r = _stand()
    _arms(R, _BELLY)
    return R, r


def _gesture(name, k):
    if name == "Eating":
        return _eat(k)
    if name in ("Tying", "DroppingAle", "UnlockingDoor", "UnlockingTrap"):
        return _work(name, k)
    if name == "ThrowingWaspNest":
        if k in (0, 8):
            return _wait(0)
        R, r = _stand(
            [0, 8, 12, 8, 10, 15, 15, 6][k], [0, 14, 31, 20, 7, -13, -13, -5][k], 5
        )
        _arms(
            R,
            [
                _REST,
                _FOLDED,
                (33, 0.56, 66, 1.37),
                _FOLDED,
                (62, 0.13, 121, 1.16),
                (83, 0.12, 100, 0.42),
                (83, 0.12, 100, 0.42),
                (38, 0.42, 72, 0.72),
            ][k],
            (34, 0.9, 64, -0.14),
        )
        return R, r
    if name == "BeingTied":
        R, r = fall._back(7)
        fall._legs(R, (-90, -86, -77, -0.085))
        fall._arms(R, (-86, -93, 0.04, 0.62))
        return R, r
    return None


def pose(name, k, n, base):
    if name in ("WaitingUpright", "Weeping", "Pointing"):
        return _wait(k)
    if name == "WaitingUprightBored":
        return _bored(k)
    if name == "WaitingUprightBoredRandom":
        R, r = _stand(-6, 0, [4, 6, 9, 12, 9, 6][k])
        _arms(
            R,
            [
                _BELLY,
                (59, 0.33, 99, 1.13),
                _FOLDED,
                (73, 0.12, 123, 1.61),
                _FOLDED,
                (59, 0.33, 99, 1.13),
            ][k],
        )
        return R, r
    if name in ("WalkingUpright", "WalkingStairs", "Turning", "RunningUpright"):
        return _gait(name, k, n)
    if name == "WaitingCrouched":
        R, r = _low()
        stride._torso(R, 40 + np.sin(2 * np.pi * k / n), 9, 8, 0, 14)
        return R, r
    if name == "WalkingCrouched":
        return _low(k)
    if name == "WaitingSword":
        R, r = idle()
        pulse = np.cos(k * np.pi / 3)
        r[:] = [0, 0.491 + 0.006 * pulse, -0.02]
        stride._torso(R, 16 + 2 * pulse, 31, 5, 1, 11)
        _arms(R, (35, 0.65, 82 + 0.9 * pulse, 0.15), (-37, 1.1, 14, -0.38))
        return stride._plant(
            R,
            r,
            {"Right": (-0.129, 0.179, 0, 0, -7), "Left": (0.119, -0.161, 12, 0, 28)},
        )
    if name.startswith("Transition"):
        result = _transition(name[10:], k, n)
    else:
        result = _gesture(name, k)
    if result is not None:
        return result
    return _wide(base) if base is not None else None

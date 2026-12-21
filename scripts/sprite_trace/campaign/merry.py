"""Town disguise and Merry Men. The body rig is in the walk fitter's space."""

import crouch
import john
import marian
import stute
import tuck
import will
from common import J, a, feet, fk, mix, np, sides, walk
from library import baseclips as _shared
from library import catalog
from stride import _arm, _cycle, _plant, _torso

TOWN, A, BILL, C, BOW, STAFF = (
    "RobinTown",
    "MerryManA",
    "MerryManB",
    "MerryManC",
    "MerryManBow",
    "MerryManStaff",
)
# Shoulder pitch, stance width, twist limit, arm swing. The armed villagers
# plant their heels wider than the two hooded patrols.
STYLE = {
    TOWN: (7, 0.086, 12, 0.54),
    A: (11, 0.091, 14, 0.62),
    BILL: (16, 0.109, 8, 0.35),
    C: (7, 0.14, 9, 0.63),
    BOW: (9, 0.066, 15, 0.74),
    STAFF: (11, 0.069, 11, 0.48),
}


def _sample(source, count, k, n):
    step = (count - 1) * k / max(1, n - 1)
    lo = int(step)
    pair = source(lo)
    if lo == step:
        return pair[0].copy(), pair[1].copy()
    return mix(pair, source(lo + 1), step - lo)


def _original(name, k, n):
    series = _shared()[name]
    return _sample(lambda j: series[j][:2], len(series), k, n)


def _pilot(mod, bank, name, k, n):
    count = catalog[bank]["actions"][name]["poses"]
    return _sample(lambda j: mod.pose(name, j, count, None), count, k, n)


def _carry(who, R, w=0, run=False):
    if who == TOWN:
        if not run:
            _arm(R, "Left", [0.44, -1, -0.11 + 0.13 * w], [-0.65, -0.87, 0.42])
    elif who == A:
        _arm(R, "Left", [0.49, -1, 0.18 + 0.27 * w], [-0.26, 0.12 + 0.17 * w, 0.94])
    elif who in (STAFF, BILL):
        # The fork is carried across the belt; the hooded man holds the
        # shorter staff further out, with the right end raised.
        rise = 0.24 if who == STAFF else 0.10
        _arm(
            R, "Right", [-0.44, -1, 0.24 - 0.3 * w], [0.41, -0.24 + rise + 0.35 * w, 1]
        )
        _arm(
            R,
            "Left",
            [0.48, -1, 0.14 + 0.21 * w],
            [-0.22, -0.63 - rise - 0.25 * w, 0.94],
        )
    elif who == C:
        _arm(R, "Right", [-0.53, -1, 0.24], [0.74, 0.65 + 0.12 * w, 0.77])
    elif who == BOW:
        _arm(R, "Left", [0.32, -1, -0.17 + 0.54 * w], [-0.03, -0.48 + 0.38 * w, 0.95])


def _rest(who, breath=0, bored=False, gesture=0):
    lean, width, _, _ = STYLE[who]
    R, r = john.stance(
        0.548 + 0.003 * breath,
        lean * 0.58 + breath,
        -7 if who in (A, TOWN) else 0,
        breath,
        width,
        0.018,
        nod=lean * 0.45,
    )
    for side, h, _ in sides:
        _arm(R, side, [0.27 * h, -1, -0.08], [0.02 * h, -1, 0.28])
    _carry(who, R)
    if bored:
        if who == TOWN:
            for side, h, _ in sides:
                _arm(R, side, [h * 0.93, -0.7, -0.22], [-h * 0.73, -0.66, 0.47])
            _torso(R, 0, -12 * gesture, 0, 41 * gesture, 2)
        elif who == A:
            _arm(
                R,
                "Right",
                [-0.69, -1, 0.07 + 0.63 * gesture],
                [0.77, -0.21 + 1.23 * gesture, 0.72 - 0.63 * gesture],
            )
        elif who in (C, BILL) and gesture:
            _arm(
                R,
                "Left",
                [0.44 + 0.4 * gesture, -1 + 1.25 * gesture, 0.15],
                [-0.61, -0.87 + 1.71 * gesture, 0.65 - 0.8 * gesture],
            )
    return R, r


def _travel(who, t, mode):
    lean, width, twist, amplitude = STYLE[who]
    run = mode == "RunningUpright"
    if run:
        R, r = _cycle(round(t * 16) % 16, True)
    elif mode == "WalkingUpright":
        R, r = walk(t)
    else:
        R, r = _cycle(round(t * 12) % 12)
    w = np.sin(2 * np.pi * t)
    _torso(
        R,
        lean + (12 if run else 0) + 1.4 * w * w,
        -twist * w * (1.4 if run else 1),
        -2 * np.cos(2 * np.pi * t),
        -4 * w,
        lean * 0.67 + 5 * run,
    )
    # Keep heel roll and longitudinal travel, fit the individual stance.
    points = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    goals = {}
    for side, h, _ in sides:
        foot = J[side + "Foot"]
        angle = np.degrees(np.arctan2(R[foot, 2, 1], R[foot, 1, 1]))
        lift = max(0, points[foot, 1] + np.min(feet[side] @ R[foot, 1]))
        goals[side] = (
            h * width * 0.64,
            points[foot, 2],
            angle,
            lift,
            h * (9 if who == BILL else 4),
        )
        d = h * w * amplitude
        _arm(
            R,
            side,
            [h * 0.28, -1, -0.25 + d * (1.7 if run else 1)],
            [
                -h * (0.09 + 0.35 * d),
                (-0.21 if run else -0.89) + 0.58 * d,
                0.86 if run else 0.39 + 0.46 * d,
            ],
        )
    _carry(who, R, w, run)
    return _plant(R, r, goals)


def _locomotion(who, name, k, n):
    if name in ("WalkingUpright", "RunningUpright", "WalkingStairs", "Turning"):
        return _travel(who, k / n, name)
    if name.startswith("WaitingUpright"):
        return _rest(
            who,
            np.sin(2 * np.pi * k / n),
            "Bored" in name,
            np.sin(np.pi * k / (n - 1)) ** 2 if "Random" in name else 0,
        )
    if name.startswith("Transition"):
        modes = (
            "WaitingUpright",
            "WaitingUprightBored",
            "WalkingUpright",
            "RunningUpright",
        )
        for src in modes:
            for dst in modes:
                if name != "Transition" + src + dst:
                    continue
                t = k / max(1, n - 1)

                def sample(key, phase):
                    if key.startswith("Waiting"):
                        return _rest(who, bored="Bored" in key)
                    return _travel(who, phase, key)

                lead = sample(src, t * 0.42 if src == "RunningUpright" else 0)
                lag = sample(dst, 0)
                return mix(lead, lag, (k + 1) / n)


def _combat(who, name, k, n, base):
    t = k / max(1, n - 1)
    if name in ("TransitionRaisingSword", "TransitionLoweringSword"):
        return mix(
            _rest(who),
            _combat(who, "WaitingSword", 0, 1, _original("WaitingSword", 0, 1)),
            t if "Raising" in name else 1 - t,
        )
    R, r = base[0].copy(), base[1].copy()
    guard = name in (
        "WaitingSword",
        "WalkingSword",
        "WalkingBackwardsSword",
        "StrafingRightSword",
        "StrafingLeftSword",
    )
    if who in (A, TOWN, C):
        if who == A:
            _arm(R, "Left", [0.54, -0.54, 0.67], [-0.54, 0.36, 0.78])
        elif who == C:
            _arm(R, "Left", [0.39, -1, -0.17], [0.12, -0.93, 0.29])
        else:
            _arm(R, "Left", [0.83, -0.44, -0.68], [0.34, -0.81, -0.44])
        if guard:
            if who == TOWN:
                _torso(R, 5, 55, look=1, nod=3)
                _arm(R, "Right", [-0.21, -0.57, 0.79], [-0.21, -0.21, 0.97])
            elif who == A:
                _arm(R, "Right", [-0.42, -0.97, 0.28], [0.09, 0.15, 1])
            else:
                _torso(R, 13, 9, nod=7)
                _arm(R, "Right", [-0.26, -1, 0.26], [0.32, 0.02, 1])
                if name == "WaitingSword":
                    r[1] = 0.521
                    _plant(
                        R,
                        r,
                        {s: (h * 0.138, -h * 0.037, 0, 0, h * 17) for s, h, _ in sides},
                    )
        if name.startswith("Parrying") and who != A:
            _arm(R, "Right", [-0.66, 0.18, 0.84], [0.75, 0.54, 0.42])
    elif who == BILL and guard:
        _torso(R, 19, 49, 1, 2, 10)
        _arm(R, "Right", [-0.21, -0.57, 0.82], [0.50, -0.19, 0.97])
        _arm(R, "Left", [0.26, -1, -0.27], [-0.52, 0.04, 0.57])
    elif who == BOW and guard:
        _arm(R, "Right", [-0.41, -0.98, 0.12], [0.15, 0.42, 0.89])
        _arm(R, "Left", [0.57, -1, 0.11], [-0.33, -0.77, 0.89])
    return R, r


def _patrol(who, name, k, n):
    # These clip slots each contain exactly one copy of the standing sprite.
    if n == 1 and (
        name
        in (
            "Searching",
            "Hitting",
            "BeingStrangled",
            "DrinkingAle",
            "GettingFreeFromWasp",
            "TakingNet",
            "TransitionWaitingUprightHelpingClimbing",
            "TransitionWaitingUprightWaitingAlerted",
            "TransitionWaitingAlertedWaitingUpright",
            "TransitionCharging",
            "SleepingUpright",
            "TransitionSleepingWaitingUpright",
            "Pointing",
            "LeaningOut",
            "TransitionWaitingAlertedLeaningOut",
            "TransitionLeaningOutWaitingAlerted",
            "HandlingTarget",
            "HittingTarget",
        )
        or name.endswith("Shield")
        or name.startswith("Placeholder")
        or (who == STAFF and ("Bow" in name or "Sitting" in name))
    ):
        return _rest(who)
    if "Looking" in name:
        R, r = _rest(who)
        yaw = (1 if "Left" in name else -1) * [0, 26, 54, 31][k]
        _torso(R, 6, yaw * 0.36, look=yaw, nod=6)
        return R, r
    if "Sitting" in name:
        t = (
            1
            if name == "Sitting"
            else (k + 1) / n
            if name.endswith("Sitting")
            else 1 - (k + 1) / n
        )
        return mix(_rest(who), crouch.kneel(), t)
    if name == "WakingUp":
        depth = [0, 0.18, 0.41, 0.65, 0.92, 1, 0.65, 0.41, 0.18][k]
        pair = mix(_rest(who), crouch.kneel(1), depth)
        if k in (4, 5):
            _arm(pair[0], "Right", [-0.17, -1, 0.18], [0.13, -1, 0.26])
        return pair
    if "Menacing" in name:
        t = (
            1
            if name == "Menacing"
            else (k + 1) / n
            if name.endswith("Menacing")
            else 1 - (k + 1) / n
        )
        start = _original("WaitingSword", 0, 1)
        R, r = john.stance(0.462, 29, -24, width=0.095, step=0.165, nod=19)
        _arm(R, "Right", [-0.66, -0.13, -0.39], [0.27, -0.88, 0.58])
        _arm(R, "Left", [0.31, -0.87, 0.65], [-0.17, -0.75, 0.84])
        return mix(start, (R, r), t)
    if "LeaningOut" in name:
        return _original(name.removesuffix("LeaningOut"), k, n)


def pose(who, name, k, n, base):
    if who not in STYLE:
        raise ValueError(who)
    if who in (BOW, STAFF):
        patrol = _patrol(who, name, k, n)
        if patrol is not None:
            return patrol
        if name in ("TurningAlerted", "WalkingStairsAlerted"):
            name = name.removesuffix("Alerted")
        else:
            name = name.replace("Alerted", "Upright")
        if name == "WaitingUprightBoredRandom":
            name = "WaitingUpright"
        if name == "StrikingDownSword":
            return _original("StrikingStraightSword", k, n)
    move = _locomotion(who, name, k, n)
    if move is not None:
        return move
    if name.endswith("Anonymous"):
        pair = _original(name.removesuffix("Anonymous"), k, n)
        # Keep the cloaked stance narrow and the boots almost parallel.
        R, r = pair
        p = _rest(TOWN)
        for side, _, _ in sides:
            for key in ("UpLeg", "Leg", "Foot", "ToeBase"):
                b = J[side + key]
                R[b] = p[0][b]
        R[a.hip] = p[0][a.hip]
        return R, p[1]
    if name.endswith("Crenel"):
        return stute.pose(name, k, n, None)
    if name.endswith("Shield") or name == "StrikingDownSword":
        return _pilot(will, "WillScarlet", name, k, n)
    if name in ("Tying", "UnlockingTrap", "UnlockingDoor", "ThrowingApple"):
        return _pilot(stute, "Stuteley", name, k, n)
    if name in ("WakingUp", "Healing") or (who == BILL and name == "Eating"):
        return _pilot(marian, "LadyMarian", name, k, n)
    if name == "Eating":
        return _pilot(tuck, "Friar Tuck", name, k, n)
    if name in ("Whistling", "UsingLever") or "Corpse" in name:
        return _pilot(john, "LittleJohn", name, k, n)
    if base is None:
        base = _original(name, k, n)
    if name.startswith(
        (
            "Striking",
            "Parrying",
            "Executing",
            "Strafing",
            "WalkingSword",
            "WalkingBackwardsSword",
            "Provoking",
            "TransitionRaisingSword",
            "TransitionLoweringSword",
            "WaitingSword",
        )
    ):
        return _combat(who, name, k, n, base)
    if name in ("WaitingCrouched", "WalkingCrouched"):
        R, r = base[0].copy(), base[1].copy()
        _carry(who, R, np.sin(2 * np.pi * k / n) * 0.37)
        return R, r
    return base[:2]

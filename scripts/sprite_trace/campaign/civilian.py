"""Civilian gait, gestures and seated poses on the shared motion skeleton."""

from functools import lru_cache

import crouch
import fall
import stride
import tuck
from common import J, a, feet, fk, idle, mix, np, sides, walk

# Torso pitch, elbow clearance, arm swing, step length, hip sway, stance width.
_STYLE = {
    "Allan": (2, 0.35, 22, 1.00, 0.013, 0.094),
    "Child": (7, 0.42, 28, 0.84, 0.019, 0.082),
    "Godwin": (8, 0.58, 19, 0.94, 0.021, 0.111),
    "ManCivilianFriend": (5, 0.39, 23, 0.99, 0.016, 0.099),
    "ManCivilianOld": (18, 0.38, 14, 0.82, 0.018, 0.087),
    "ManCivilianPoor": (13, 0.32, 17, 0.91, 0.017, 0.089),
    "ManCivilianRich": (3, 0.43, 19, 0.96, 0.012, 0.102),
    "MarianneWedding": (1, 0.48, 11, 0.82, 0.011, 0.061),
    "Priest": (4, 0.54, 17, 0.85, 0.020, 0.112),
    "PrinceJohn": (-2, 0.43, 20, 0.96, 0.012, 0.097),
    "Ranulph": (12, 0.34, 19, 0.94, 0.016, 0.092),
    "TaxeCollector": (-1, 0.66, 16, 0.81, 0.026, 0.13),
    "WomanCivilianFriend": (3, 0.24, 16, 0.91, 0.022, 0.061),
    "WomanCivilianPoor": (8, 0.21, 13, 0.83, 0.019, 0.058),
    "WomanCivilianRich": (0, 0.27, 12, 0.87, 0.021, 0.062),
}
_FOLDED = (10, 0.13, 55, 1.7)
_HIP = (-16, 0.78, 40, 1.11)
_EYES = (65, 0.25, 163, 1.04)


def _rest(who, phase=0):
    lean, width, _, _, _, stance = _STYLE[who]
    R, r = idle()
    breath = np.cos(phase)
    r[:] = [0, 0.556 + 0.002 * breath, -0.01]
    stride._torso(R, lean + 0.75 * breath, 0, 0, 0, lean * 0.71 + breath)
    goals = {s: (h * stance, h * 0.023, 0, 0, h * 13) for s, h, _ in sides}
    stride._plant(R, r, goals)
    arm = (-6, width + 0.014 * breath, 16 + 2 * breath, 0.09)
    hands = {
        "Allan": (arm, _HIP),
        "Godwin": (arm, arm),
        "Ranulph": (_HIP, _HIP),
        "ManCivilianRich": (_HIP, arm),
        "PrinceJohn": (arm, _HIP),
        "Priest": ((12, 0.43, 65, 1.62),),
        "TaxeCollector": ((4, 0.66, 35, 0.49),),
        "WomanCivilianFriend": (_FOLDED,),
        "WomanCivilianPoor": (_FOLDED,),
        "WomanCivilianRich": (_FOLDED, _HIP),
    }
    tuck._arms(R, *hands.get(who, (arm,)))
    return R, r


def _bored(who, t):
    R, r = _rest(who)
    # Distinct fidgets peak in the middle of the random wait.
    gestures = {
        "ManCivilianOld": ((49, 0.6, 171, 0.72),),
        "ManCivilianPoor": ((47, 0.6, 157, 0.67),),
        "ManCivilianRich": ((56, 0.41, 146, 1.14),),
        "Child": ((29, 0.3, 102, 1.39),),
        "WomanCivilianRich": ((57, 0.37, 149, 0.98),),
        "Godwin": ((57, 0.53, 166, 0.7),),
        "PrinceJohn": (_EYES,),
        "Ranulph": ((34, 0.22, 112, 1.62),),
        "Allan": ((27, 0.26, 103, 1.52),),
    }
    turn = np.sin(2 * np.pi * t)
    stride._torso(R, _STYLE[who][0] + 5, turn * 10, 3 * turn, turn * 25, 14)
    if who == "Godwin":
        tuck._arm(R, "Left", gestures[who][0])
    elif (
        who.startswith("ManCivilian")
        and who != "ManCivilianFriend"
        or who in ("Child", "WomanCivilianRich")
    ):
        tuck._arm(R, "Right", gestures[who][0])
    else:
        tuck._arms(R, *gestures.get(who, (_FOLDED,)))
    return mix(_rest(who), (R, r), np.sin(np.pi * t) ** 0.8)


@lru_cache(maxsize=64)
def _limbs(kind, tick):
    if kind == "WalkingUpright":
        return walk(tick / 22)
    if kind == "RunningUpright":
        return stride._cycle(tick, True)
    return stride._cycle(tick)


def _gait(who, kind, k, n):
    run = kind == "RunningUpright"
    # Most running rows expose the same pose twice. Wedding has single frames.
    if run:
        tick = k * 16 // n
    elif kind == "WalkingUpright":
        tick = k
    elif kind == "Turning":
        tick = [0, 2, 3, 4, 6, 8, 9, 10][k]
    else:
        tick = k
    R, r = _limbs(kind, tick)
    R, r = R.copy(), r.copy()
    lean, width, swing, length, sway, stance = _STYLE[who]
    wave = np.sin(
        2 * np.pi * tick / (16 if run else 22 if kind == "WalkingUpright" else 12)
    )
    r[0] = -wave * sway
    pitch = (14 + lean * 0.53 if run else lean + 1) + wave**2 * 1.6
    stride._torso(
        R,
        pitch,
        -wave * (24 if run else 13),
        wave * sway * 153,
        -4 * wave,
        pitch * 0.45,
    )
    # Shorten the stride inside the skirt or habit. Refit the knees after
    # adjusting the ankles rather than moving the whole leg sideways.
    P = (fk(R, r)[:, :3, 3] - a.origin) / a.height
    goals = {}
    for s, h, _ in sides:
        foot = J[s + "Foot"]
        F = R[foot]
        angle = np.rad2deg(np.arctan2(-F[1, 2], F[1, 1]))
        clearance = max(0.0, P[foot, 1] + np.min(feet[s] @ F[1]))
        goals[s] = (h * stance * 0.62, P[foot, 2] * length, angle, clearance, h * 5)
        drive = wave * h
        arm = (-9 + swing * drive, width, 19 + swing * drive, 0.14)
        if run:
            arm = (-13 + 39 * drive, width + 0.09, 87 + 31 * drive, 0.22 + 0.29 * drive)
            if who in (
                "Child",
                "ManCivilianOld",
                "ManCivilianPoor",
                "WomanCivilianPoor",
            ):
                arm = (60 + 38 * drive, width + 0.22, 96 + 22 * drive, -0.21)
            if who == "WomanCivilianRich":
                arm = (-24 + drive * 32, 0.9, 42 + drive * 37, -0.31)
        elif who in ("WomanCivilianPoor", "WomanCivilianRich"):
            arm = _FOLDED
        tuck._arm(R, s, arm)
    return stride._plant(R, r, goals)


def _seated(who):
    R, r = idle()
    lean, width, _, _, _, stance = _STYLE[who]
    if who == "ManCivilianPoor":
        fall._torso(R, 21, 79, 64)
        fall._legs(R, (2, 96, 99, 0.13))
        tuck._arms(R, (8, 0.16, 3, 0.1))
        r[:] = [0, 0.307, -0.06]
    elif who == "Child":
        return crouch.kneel(0.45)
    else:
        r[:] = [0, 0.35, -0.163]
        stride._torso(R, -19 if who == "PrinceJohn" else lean * 0.48, 0, 0, 0, 4)
        fall._legs(R, (-86, 6, 0, stance * 0.88))
        tuck._arms(R, (5, width * 0.58, 55, 0.23))
    return R, r


def _special(who, k, n):
    R, r = idle()
    phase = 2 * np.pi * k / n
    if who in ("Godwin", "Ranulph"):
        r[:] = [0, 0.112, -0.114]
        fall._torso(R, 6, 35, 43 + np.cos(phase))
        fall._legs(R, (-143, -51, -58, 0.07), (-127, -20, -12, 0.14))
        tuck._arms(R, (28, 0.34, 55, 0.95), (44, 0.23, 77, 1.03))
    elif who == "Allan":
        R, r = tuck._work("DroppingAle", 5)
        tuck._arms(R, (19, 0.16, 29 + 18 * np.sin(phase), 0.15), (-32, 0.43, -69, 0.22))
        return mix(_rest(who), (R, r), [0, 0.54, 0.94, 1, 1, 0.94, 0.54, 0][k])
    elif who.startswith(("ManCivilian", "WomanCivilian")):
        r[:] = [0, 0.278, -0.04]
        fall._torso(R, 6, 35, 52 + 3 * np.cos(phase))
        fall._legs(R, (-19, 95, 96, 0.18))
        tuck._arms(R, (54, 0.22, 139 + np.sin(phase) * 4, 0.74))
    else:
        return _rest(who, phase)
    return R, r


def _beggar(name, k, n):
    R, r = idle()
    r[:] = [0, 0.114, -0.065]
    fall._legs(R, (-87, -89, -72, 0.06), (-151, -18, -12, 0.24))
    opening = np.sin(k * np.pi / n) ** 2 if name == "BeggarShowingFace" else 0
    lift = {
        "WaitingUprightBored": 0,
        "ReceivingPurse": [0, 0.09, 0.19, 0.53, 0.9, 1][k % 6],
        "WaitingWithPurse": 1,
        "TransitionWaitingWithPurseWaitingUpright": 1 - k / max(n - 1, 1),
        "BeggarShowingFace": opening,
    }[name]
    fall._torso(R, 7, 33 - 23 * lift, 48 - 44 * lift)
    tuck._arms(
        R,
        (9, 0.26, 39, 0.32),
        (
            63 + 34 * opening,
            0.23,
            103 + 66 * opening - 23 * lift,
            0.27 + 0.58 * opening,
        ),
    )
    return R, r


def _longchamp(name, base):
    if name.startswith("BeingDead"):
        back = "FallenBack" in name
        R, r = fall._back(7) if back else fall._forward(7)
        fall._legs(R, (-90, -89, -80, 0.025) if back else (89, 91, 157, 0.045))
        if back:
            fall._arms(R, (-74, -203, 0.5, 0.75), (-86, -145, 0.32, 0.6))
        else:
            fall._arms(R, (81, 103, 0.78, 0.2), (92, 137, 0.68, 0.4))
        r[1] = 0.098
        return R, r
    if name == "BeingTied":
        return tuck._gesture(name, 0)
    if base is None:
        raise KeyError(name)
    return base


def pose(who, name, k, n, base):
    if who in ("Guisbourne", "Longchamp", "Scatlock", "Soldier A03"):
        # These profiles share their sprite banks with soldiers.
        import soldier

        return soldier.pose(who, name, k, n, base)
    if who == "Mendicant":
        return _beggar(name, k, n)
    if who == "Longchamp Dead":
        return _longchamp(name, base)
    t = k / max(n - 1, 1)
    phase = 2 * np.pi * k / n
    if name == "BeingTied":
        return tuck._gesture(name, 0)
    if name == "WaitingUprightBoredRandom":
        return _bored(who, t)
    if (
        name in ("WaitingUpright", "WaitingUprightBored")
        or "WaitingUprightBored" in name
    ):
        return _rest(who, phase)
    if name in ("WalkingUpright", "RunningUpright", "WalkingStairs", "Turning"):
        return _gait(who, name, k, n)
    if "Sitting" in name or "Special" in name:
        if who == "MarianneWedding":
            return _rest(who, phase)
        dest = _seated(who) if "Sitting" in name else _special(who, k, n)
        if name in ("Sitting", "Special"):
            return dest
        u = t if name.startswith("TransitionWaitingUpright") else 1 - t
        R, r = mix(_rest(who), dest, u)
        if who in ("Godwin", "Ranulph") or who.startswith(
            ("WomanCivilian", "ManCivilian")
        ):
            stride._torso(
                R,
                16 * np.sin(np.pi * u) + u * (35 if "Special" in name else 4),
                0,
                0,
                0,
                16,
            )
        return R, r
    if name == "Weeping":
        if who != "Child" and not who.startswith(("ManCivilian", "WomanCivilian")):
            return _rest(who, phase)
        R, r = _rest(who)
        stride._torso(R, 16 + 3 * np.cos(phase), 0, 0, 0, 43 + 5 * np.cos(phase))
        if who.startswith("ManCivilian"):
            tuck._arm(R, "Right", (59, 0.49, 136 + 4 * np.sin(phase), 1.52))
        else:
            tuck._arms(R, (50, 0.24, 157 + 4 * np.sin(phase), 1.04))
        return R, r
    if name == "Pointing":
        if who == "MarianneWedding":
            return _rest(who, phase)
        R, r = _rest(who)
        stride._torso(R, 12, 24, 0, 2, 6)
        tuck._arm(R, "Right", (82, 0.12, 102, 0.05))
        return mix(_rest(who), (R, r), min(1.0, np.sin(np.pi * t) * 1.17))
    if name.startswith("Transition") and (
        "RunningUpright" in name or "WalkingUpright" in name
    ):

        def step(action):
            if action == "WaitingUpright":
                return _rest(who)
            if action == "RunningUpright":
                return _gait(who, action, k, 16)
            return _gait(who, action, 0, 22)

        source, target = name[10 : -len("Upright")].split("Upright")
        return mix(step(source + "Upright"), step(target + "Upright"), (k + 0.5) / n)
    if base is None:
        raise KeyError((who, name))
    if who in ("Priest", "TaxeCollector", "Godwin"):
        return tuck._wide(base)
    return base

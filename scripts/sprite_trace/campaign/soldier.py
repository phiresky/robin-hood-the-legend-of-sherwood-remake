"""Campaign infantry. All directions are in the actor's local space."""

import will
from common import J, idle, mix, np, rotate, sides, walk
from library import baseclips as _clips
from stride import _arm, _plant, _torso


def _sample(name, t):
    clip = _clips()[name]
    f = np.clip(t, 0, 1) * (len(clip) - 1)
    i = int(f)
    return mix(clip[i][:2], clip[min(i + 1, len(clip) - 1)][:2], f - i)


# Forward lean, shoulder turn, arm swing, stride phase in walk frames.
_style = {
    "Archer": (6, -6, 0.43, 0),
    "Crossbowman": (15, -13, 0.07, -5),
    "Guard A": (9, -9, 0.45, 0),
    "Guard B": (6, -6, 0.47, -2),
    "Soldier A": (9, -12, 0.47, 0),
    "Soldier B": (8, 3, 0.12, 0),
    "Officer": (11, 2, 0.56, 0),
    "Officier B": (7, -3, 0.5, 0),
    "Trainer": (4, -9, 0.22, 0),
    "Guisbourne": (10, 2, 0.6, 0),
    "sherif": (4, -3, 0.49, 0),
    "Scatlock": (11, 13, 0.13, 0),
    "Longchamp": (3, -2, 0.45, 0),
}


def _pair(p):
    return p[0].copy(), p[1].copy()


def _hand(R, side, kind):
    h = 1 if side == "Left" else -1
    upper, lower = {
        "side": ((0.25, -1, -0.13), (-0.02, -1, 0.33)),
        "hip": ((0.78, -1, -0.48), (-0.77, -0.44, 0.67)),
        "belt": ((0.45, -1, -0.18), (-0.94, -0.35, 0.76)),
        "shaft": ((0.29, -1, 0.34), (-0.1, 0.64, 1)),
        "shield": ((0.4, -1, 0.53), (-0.46, 0.63, 1)),
        "front": ((0.21, -0.74, 0.94), (-0.27, 0.25, 1)),
        "across": ((0.34, -1, -0.17), (-0.83, 0.07, 1)),
        "shoulder": ((0.39, -0.52, 0.62), (-0.46, 0.98, 0.46)),
        "high": ((0.81, 0.59, 0.56), (-0.12, 0.91, 0.29)),
        "eye": ((0.64, -0.29, 0.89), (-0.9, 1, -0.28)),
        "back": ((0.28, -1, -0.77), (-0.64, -0.48, -0.58)),
        "fold": ((0.28, -0.85, 0.56), (-1, 0.11, 0.08)),
        "draw": ((0.85, -0.37, -0.69), (-0.87, 0.34, 0.64)),
    }[kind]
    _arm(R, side, np.array(upper) * [h, 1, 1], np.array(lower) * [h, 1, 1])


def _hands(R, right, left):
    _hand(R, "Right", right)
    _hand(R, "Left", left)


def _travel(family, alert=False, base=None, t=0, mode="wait"):
    lean, yaw, swing, shift = _style[family]
    moving = mode != "wait"
    run = mode == "run"
    if mode == "walk" and shift:
        base = walk((t + shift / 22) % 1)
    if base is None:
        base = _sample("WaitingUpright", t)
    R, r = _pair(base)
    phase = 2 * np.pi * (t + (shift / 22 if mode == "walk" else 0))
    u = np.sin(phase) if moving else 0
    breath = 0.8 * np.sin(phase)
    if run:
        lean += 14
    if alert:
        lean += 7
    if not moving:
        lean = lean * 0.73 + breath
    _torso(
        R,
        lean,
        yaw - 25 * swing * u,
        -1.7 * np.cos(phase) * moving,
        -4 * u,
        lean * 0.52 + breath,
    )
    for side, h, _ in sides:
        drive = h * swing * u
        if run:
            _arm(
                R,
                side,
                [0.28 * h, -1, -0.4 + 1.6 * drive],
                [-0.26 * h, 0.11 + 0.75 * drive, 1],
            )
        elif moving:
            _arm(R, side, [0.24 * h, -1, -0.16 + drive], [-0.09 * h, -1, 0.41 + drive])
        else:
            _hand(R, side, "side")
    if family == "Archer":
        _hand(R, "Left", "shaft" if alert else "hip")
        if not moving:
            _hand(R, "Right", "hip")
    elif family == "Crossbowman":
        _crossbow(R, r, 0.26 if alert else -0.09, -12 if not alert else 0)
    elif family.startswith("Guard"):
        if alert:
            _hands(R, "across", "front")
        elif family == "Guard A":
            _hand(R, "Right", "shaft")
        else:
            _hand(R, "Left", "shoulder" if moving else "shaft")
    elif family in ("Soldier A", "Trainer"):
        _hand(R, "Left", "shield")
        if alert or not moving:
            _hand(R, "Right", "across" if alert else "hip")
    elif family == "Soldier B":
        _hands(R, "across", "across" if alert else "belt")
    elif family == "Scatlock":
        _hands(R, "shaft" if alert else "shoulder", "shield")
    elif alert and family in ("Longchamp", "Guisbourne", "sherif"):
        _hands(R, "across", "back" if family != "Guisbourne" else "hip")
    elif family == "Officier B" and not moving:
        _hands(R, "back", "back")
    return R, r


def _special(family, t):
    R, r = _travel(family)
    wave = np.sin(2 * np.pi * t)
    if family == "Crossbowman":
        _hands(R, "fold", "fold")
        _torso(R, 18 + wave, 8, nod=34 + wave * 4)
    elif family == "Archer":
        _arm(R, "Right", [-0.64, -1, 0.27], [0.51, 0.71 + wave, 0.82])
        _arm(R, "Left", [0.64, -1, 0.27], [-0.51, 0.71 - wave, 0.82])
        _torso(R, 1, 2 * wave, look=wave * 12, nod=-16 + 6 * wave)
    elif family.startswith("Guard"):
        side = "Left" if family == "Guard A" else "Right"
        _torso(R, 9 + 8 * wave, 15 * wave, look=31 * wave, nod=14 + 12 * wave)
        raised = idle()[0]
        _hand(raised, side, "eye")
        for part in ("Arm", "ForeArm", "Hand"):
            i = J[side + part]
            R[i] = mix((R, r), (raised, r), max(0, np.sin(4 * np.pi * t - 0.6)))[0][i]
    elif family == "Soldier B":
        _torso(R, 34 + 3 * wave, 21, roll=17, nod=36)
        _hands(R, "across", "belt")
    elif family == "Soldier A":
        if t > 0.5:
            _hand(R, "Right", "eye")
        _torso(R, 3, -7, look=18 * wave, nod=6 * wave)
    elif family in ("Officer", "Officier B"):
        _hands(R, "fold", "fold")
        _torso(R, 1, 0, look=11 * wave, nod=-4 + wave * 2)
    elif family in ("sherif", "Guisbourne", "Longchamp"):
        _hands(R, "hip", "hip")
        _torso(R, -3, 3, look=wave * 22, nod=wave * 5)
    elif family == "Scatlock":
        _hands(R, "across", "belt")
    return R, r


def _gesture(family, name, t):
    R, r = _travel(family, "Alerted" in name)
    weight = np.sin(np.pi * t)
    if name.startswith("Looking"):
        sign = 1 if "Left" in name else -1
        _torso(R, 7, sign * 27 * weight, look=sign * 68 * weight, nod=5)
        return R, r
    if name in (
        "Placeholder161",
        "SleepingUpright",
        "TransitionSleepingWaitingUpright",
    ):
        f = (
            t
            if name == "Placeholder161"
            else 1 - t
            if name.startswith("Transition")
            else 0.95 + 0.05 * np.sin(2 * np.pi * t)
        )
        sleep = _pair((R, r))
        _torso(sleep[0], 26, 5, nod=54)
        _hand(sleep[0], "Left" if family == "Guard A" else "Right", "fold")
        return mix((R, r), sleep, f)
    if name == "BeingTied":
        R, r = _sample("BeingUnconscious", 0)
        _hands(R, "back", "back")
        return R, r
    if name == "GatheringSoldiers" and family not in (
        "Officer",
        "Officier B",
        "sherif",
        "Guisbourne",
        "Longchamp",
        "Scatlock",
        "Trainer",
    ):
        return _travel(family, True)
    p = _pair((R, r))
    S, b = p
    if name == "BeingStrangled":
        _hands(S, "eye", "eye")
        _torso(S, -21, 9 * np.sin(4 * np.pi * t), nod=-34)
    elif name in ("DrinkingAle", "WakingUp", "TakingNet"):
        f = 1 - abs(2 * t - 1)
        if name == "DrinkingAle" and t > 0.58:
            _hand(S, "Right", "eye")
            _torso(S, -13, 4, nod=-36)
        else:
            _torso(S, 63, -7, nod=48)
            b[1] = 0.423
            _plant(
                S, b, {"Left": (0.1, 0.117, 0, 0, 7), "Right": (-0.1, -0.12, 0, 0, -12)}
            )
            _arm(S, "Right", [-0.28, -1, 0.03], [0.16, -1, 0.32])
            _hand(S, "Left", "back")
        weight = min(1, f * 1.35)
    elif name == "GettingFreeFromWasp":
        for s, h, _ in sides:
            _arm(
                S,
                s,
                [h, 0.33 + 0.79 * h * np.sin(4 * np.pi * t), 0.18],
                [-0.7 * h, 0.84, 0.39 * h * np.cos(4 * np.pi * t)],
            )
        _torso(
            S, 26, 29 * np.sin(4 * np.pi * t), roll=17 * np.cos(4 * np.pi * t), nod=28
        )
    elif name == "Weeping":
        _hands(S, "eye", "eye")
        _torso(S, 23 + 4 * np.sin(4 * np.pi * t), 2, nod=35)
        weight = 1
    elif name in ("Pointing", "Placeholder155", "GatheringSoldiers"):
        _torso(S, 5, -12, look=8, nod=-8)
        side = "Left" if family == "Guard A" else "Right"
        if name == "Pointing":
            _arm(S, side, [0.08, -0.14, 1], [0.02, 0.08, 1])
        else:
            _hand(S, side, "high")
        weight = min(1, 1.4 * weight)
    else:
        raise KeyError(name)
    return mix((R, r), p, weight)


def _shoot(family, name, t):
    tilted = "LeaningOut" in name
    plain = name.replace("LeaningOut", "")
    R, r = _sample(plain, t)
    if family == "Crossbowman":
        level = 1
        if "Raising" in name:
            level = t
        elif "Lowering" in name:
            level = 1 - t
        elif "Loading" in name or "Unload" in name:
            level = -np.sin(np.pi * t)
        elif "Equip" in name or "Unequip" in name:
            level = 0
        kick = 8 * np.sin(np.pi * t) if "Shooting" in name else 0
        _torso(R, 15 - 7 * level + 14 * tilted - kick, -32, nod=14 - 8 * level)
        angle = (22 if "Up" in name else -22 if tilted else 0) + kick
        _crossbow(R, r, level, angle)
    elif tilted:
        for i in (
            "Spine02",
            "Spine01",
            "Spine",
            "LeftShoulder",
            "RightShoulder",
            "LeftArm",
            "LeftForeArm",
            "LeftHand",
            "RightArm",
            "RightForeArm",
            "RightHand",
            "neck",
            "Head",
        ):
            R[J[i]] = rotate("x", 23) @ R[J[i]]
    return R, r


def _crossbow(R, r, level, angle=0):
    from fence import _reach

    anchor = np.array([-0.034, 0.075 + 0.132 * level, 0.104])
    _reach(R, r, "Right", anchor)
    _reach(R, r, "Left", anchor + rotate("x", -angle) @ np.array([0.008, 0, 0.165]))


def _combat(family, name, t, base):
    if name.startswith("Transition") and name.endswith(
        ("RaisingSword", "LoweringSword")
    ):
        return mix(
            _travel(family),
            _combat(family, "WaitingSword", 0, None),
            t if "Raising" in name else 1 - t,
        )
    if "Menacing" in name:
        start = _combat(family, "WaitingSword", 0, None)
        R, r = _pair(start)
        _torso(R, 37, -12, nod=21)
        _hands(R, "front", "across")
        return mix(
            start,
            (R, r),
            1 if name == "Menacing" else t if name.endswith("Menacing") else 1 - t,
        )
    if name == "StrikingDownSword":
        p = _sample("StrikingLeftSword", t)
        R, r = p
        _arm(
            R,
            "Right",
            [-0.27, np.cos(np.pi * t), 0.78],
            [0.16, np.cos(np.pi * t), 0.88],
        )
        _hand(R, "Left", "front")
    else:
        R, r = _pair(base) if base is not None else _sample(name, t)
    if family not in (
        "Guard A",
        "Guard B",
        "Archer",
        "Crossbowman",
        "Soldier B",
        "Scatlock",
    ):
        if family in ("Soldier A", "Trainer"):
            _hand(R, "Left", "shield")
        else:
            _arm(R, "Left", [0.61, -0.77, -0.44], [0.28, -0.85, 0.61])
    if name == "WaitingSword" or name.startswith(("Walking", "Strafing")):
        if family == "Crossbowman":
            _crossbow(R, r, 0)
        elif family == "Scatlock":
            _hands(R, "shaft", "shield")
        elif family == "Soldier B":
            _hands(R, "across", "across")
        elif family.startswith("Guard"):
            _hands(R, "shaft", "front")
        elif family == "Archer":
            _hands(R, "across", "front")
        else:
            _hand(R, "Right", "side")
    return R, r


def pose(who, name, k, n, base):
    family = who.rstrip("0123456789").removesuffix(" Dead")
    if family == "Sherif":
        family = "sherif"
    t = k / max(n - 1, 1)
    u = k / n
    if name.endswith("Shield"):
        if name == "ParryingShield":
            return will.pose(name, round(t * 5), 6, None)
        return will.pose(name, k, n, None)
    if name in (
        "WaitingUpright",
        "WalkingUpright",
        "WalkingAlerted",
        "WaitingAlerted",
        "RunningUpright",
        "Turning",
        "TurningAlerted",
        "WalkingStairs",
        "WalkingStairsAlerted",
    ):
        mode = (
            "wait"
            if name.startswith("Waiting")
            else "run"
            if name == "RunningUpright"
            else "walk"
            if name in ("WalkingUpright", "WalkingAlerted")
            else "steps"
        )
        plain = name.replace("Alerted", "Upright" if mode in ("wait", "walk") else "")
        return _travel(
            family,
            "Alerted" in name,
            base if base is not None else _sample(plain, t),
            u,
            mode,
        )
    if name.startswith(
        ("ClimbingLadder", "TransitionClimbing", "TransitionWaitingUprightClimbing")
    ):
        plain = (
            name.replace("Alerted", "")
            .replace("UpWaitingUpright", "UpWaitingCrouched")
            .replace(
                "WaitingUprightClimbingLadderDown", "WaitingCrouchedClimbingLadderDown"
            )
        )
        return _sample(plain, t)
    if "LeaningOut" in name and "Bow" not in name:
        R, r = _travel(family, True)
        leaned = _pair((R, r))
        _torso(leaned[0], 39, 8, nod=39 + 4 * np.sin(2 * np.pi * u))
        _hands(leaned[0], "side", "front")
        return mix(
            (R, r),
            leaned,
            1 if name == "LeaningOut" else t if name.endswith("LeaningOut") else 1 - t,
        )
    if name.endswith(("Bow", "BowUp", "BowLeaningOut")) and name.startswith(
        ("Aiming", "Shooting", "Transition")
    ):
        return _shoot(family, name, t)
    if name == "TransitionCharging":
        R, r = _travel(family, True, _sample("RunningUpright", t), u, "run")
        _hand(R, "Right", "high")
        return mix(_travel(family, True), (R, r), np.sin(np.pi * t))
    if name.startswith("Transition") and "Alerted" in name:
        if "WaitingUpright" in name:
            return mix(
                _travel(family),
                _travel(family, True),
                t if name.endswith("Alerted") else 1 - t,
            )
        plain = name.replace("Alerted", "Upright")
        return _travel(
            family,
            True,
            _sample(plain, t),
            u * 0.5,
            "run" if "Running" in name else "steps",
        )
    if "Sitting" in name:
        p = _travel(family)
        R, r = _pair(p)
        r[:] = [0, 0.335, -0.08]
        _plant(
            R, r, {"Left": (0.12, 0.172, 0, 0, 8), "Right": (-0.12, 0.149, 0, 0, -13)}
        )
        _torso(R, 12, 4, nod=5)
        return mix(
            p,
            (R, r),
            1 if name == "Sitting" else t if name.endswith("Sitting") else 1 - t,
        )
    if "Special" in name:
        if name == "Special":
            return _special(family, u)
        return mix(
            _travel(family),
            _special(family, 0),
            t if name.endswith("Special") else 1 - t,
        )
    if (
        "Menacing" in name
        or name.startswith(
            (
                "Striking",
                "Parrying",
                "TransitionRaisingSword",
                "TransitionLoweringSword",
            )
        )
        or name
        in (
            "WaitingSword",
            "WalkingSword",
            "WalkingBackwardsSword",
            "StrafingRightSword",
            "StrafingLeftSword",
            "ExecutingSword",
        )
    ):
        return _combat(family, name, t, base)
    if base is not None:
        return base
    if name in _clips():
        return _sample(name, t)
    return _gesture(family, name, t)

"""Fit the trainer's buckler and the nobles' swords during reactions."""

import numpy as np
from armfit import align, unit
from motion_entry import _overlap
from motion_search import _ease_roll
from repair_mounted import _catalog, _dimensions, _hand, _put

# Right palm, blade axis and left palm in sprite space. The trainer
# raises the sword above the helmet as he leans back, then lowers it.
_REACTION = (
    ((-12, 27, 1), (0, 4, 16), (10, 28, 6)),
    ((-15, 37, 8), (3, 12, 10), (10, 30, 1)),
    ((-15, 49, 1), (8, 15, -2), (10, 33, -4)),
    ((-15, 53, -5), (9, 14, -4), (10, 35, -7)),
    ((-16, 55, -10), (10, 13, -4), (10, 37, -10)),
    ((-16, 56, -8), (10, 13, -4), (10, 36, -9)),
    ((-15, 55, -6), (10, 13, -4), (10, 35, -8)),
    ((-15, 53, -4), (9, 14, -4), (10, 33, -6)),
    ((-15, 49, 1), (8, 15, -2), (10, 32, -4)),
    ((-15, 37, 8), (3, 12, 10), (10, 30, 1)),
    ((-12, 27, 1), (0, 4, 16), (10, 28, 6)),
    ((-12, 27, 1), (0, 4, 16), (10, 28, 6)),
)
_ROLL = (
    ((-9, 24, 7), (0, -10, 14), (9, 23, 7)),
    ((-9, 18, -9), (0, -15, -7), (9, 17, -9)),
    ((-9, 8, -2), (0, 0, -16), (9, 8, -2)),
    ((-9, 14, 9), (0, 14, -8), (9, 14, 9)),
)


def _trainer(name, k):
    if name == "Placeholder155":
        return _REACTION[k], (1, 0, 0.28)
    if name == "FallingInHole":
        return ((-11, 31 - k * 1.6, 11 - k), (0, 12 - k, 12 + k), (10, 30 - k, 10)), (
            1,
            0,
            0.15,
        )
    if name == "LeaningOut":
        return ((-13, 24, 0), (0, 4, 16), (10, 27, 7)), (1, 0, 0.2)
    if name == "Rolling":
        return _ROLL[k], (1, 0, 0.2)
    return ((-4, 38 - k * 2, 11), (0, 16, 5), (4, 35 - k * 2, 11)), (0, 0, 1)


def _rest(name):
    return "Waiting" in name or name in (
        "Special",
        "SleepingUpright",
        "TransitionRaisingSword",
        "TransitionLoweringSword",
    )


def select(bank, actions):
    targets = set()
    if bank in ("Guisbourne", "Sherif", "sherif", "Longchamp", "Trainer"):
        targets.update(("DyingSword", "Rolling"))
    if bank == "Guisbourne":
        targets.update(("Provoking", "ParryingLeftSmalltalk"))
    if bank == "Trainer":
        targets.update(
            name
            for name in actions
            if _rest(name)
            and (
                "Upright" in name
                or "Alerted" in name
                or name == "Special"
                or "Crouched" in name
                or name.endswith(("RaisingSword", "LoweringSword"))
            )
        )
        targets.update(("FallingInHole", "Placeholder155", "LeaningOut"))
    return targets & actions, repair, ()


def repair(bank, clip, actor, tracks, original):
    name = clip.name
    bind, h, px = _dimensions(actor, bank)
    for k in range(len(clip.extras["frames"])):
        pose = actor.transforms({key: v[k] for key, v in tracks.items()})

        def hand(side, target, k=k, pose=pose):
            return _hand(actor, bind, pose, h, tracks, k, side, np.array(target) / px)

        if bank == "Trainer":
            if name == "DyingSword" and k > 1:
                continue
            if _rest(name):
                # Multiple transitions repeat the low guard, including the
                # single frame immediately before and after the wall lean.
                idle = _catalog()[bank]["actions"]["WaitingUpright"]["id"]
                minimum = (
                    0.89 if name == "TransitionWaitingAlertedWalkingAlerted" else 0.97
                )
                if _overlap(bank, idle, clip.extras["actionId"], k) < minimum:
                    continue
                (p, axis, left), normal = _trainer("LeaningOut", k)
            else:
                (p, axis, left), normal = _trainer(name, k)
            if name == "TransitionWalkingAlertedWaitingAlerted" and k == 0:
                # The buckler descends over both keys as the leading foot stops.
                wrist = pose[actor.names["LeftHand"], :3, 3] * px
                left = 0.45 * wrist + 0.55 * np.array(left)
            grip = hand("Right", p)
            normal = unit(np.array(normal))
            center = hand("Left", left) + normal * 1.5 / px
            _put(tracks, k, "Shield", center, align([0, 0, 1], normal))
        elif name == "Rolling":
            # The sheathed blade follows the belt. The sheath tip sweeps
            # forward past the knees before the actor rolls onto his chest.
            out = unit(
                np.array([(-3, -5, -22), (-4, -21, -8), (-5, -6, 21), (-5, 12, 19)][k])
            )
            belt = pose[actor.names["Hips"], :3, 3] + np.array([7, 2, 0]) / px
            rot = align([0, 1, 0], out)
            _put(tracks, k, "Scabbard", belt, rot)
            _put(tracks, k, "Sword", belt + out * 4 / px, rot @ np.diag([-1, -1, 1]))
            continue
        elif name == "DyingSword":
            if k > 0:
                tracks["Sword", "scale"][k] = 0
                continue
            grip = hand("Right", (-5, 36, 9))
            tip = {"Guisbourne": (3, 57, 6), "Longchamp": (14, 55, 10)}.get(
                bank, (-2, 56, 4)
            )
            axis = np.array(tip) / px - grip
        elif name == "Provoking":
            if k != 4:
                continue
            grip = hand("Right", (-9, 33, 18))
            axis = np.array([2, 55, 10]) / px - grip
        else:
            if k not in (3, 4):
                continue
            grip = hand("Right", (-10, 43, 16))
            axis = np.array([8, 27, 25]) / px - grip
        _put(
            tracks,
            k,
            "Sword",
            grip,
            align([0, 1, 0], unit(np.asarray(axis, dtype=float))),
        )
    if bank == "Trainer" and name == "Rolling":
        _ease_roll(actor, tracks)

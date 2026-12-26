"""Reconcile the transition keys that share a drawing with a neighboring clip."""

import numpy as np
from batches import height
from motion_entry import _PREVIOUS, _overlap
from repair_cast import tracks_for

# Direction names on the alerted ladder describe the approach. Its
# landing uses the alert stance, not the ordinary upright stance.
_END = {
    "ClimbingLadderDownWaitingUprightAlerted": "WaitingAlerted",
    "ClimbingLadderUpWaitingUprightAlerted": "WaitingAlerted",
    "WaitingAlertedWaitingUprightOfficer": "WaitingUpright",
    "CrouchingDown": "WaitingCrouched",
    "CrouchingUp": "WaitingUpright",
    "RaisingSword": "WaitingSword",
    "LoweringSword": "WaitingUpright",
}
_START = {
    **_PREVIOUS,
    "TransitionWalkingUprightRunningUpright": "WalkingUpright",
    "TransitionWalkingAlertedRunningAlerted": "WalkingAlerted",
    "TransitionRunningUprightWalkingCrouched": "RunningUpright",
    "TransitionWalkingUprightWalkingCrouched": "WalkingUpright",
}
_STATES = (
    "WaitingUpright",
    "WaitingAlerted",
    "WaitingSword",
    "WaitingCrouched",
    "WalkingUpright",
    "WalkingAlerted",
    "WalkingCrouched",
    "RunningUpright",
    "RunningAlerted",
    "ClimbingLadderDown",
    "ClimbingLadderDownAlerted",
    "ParryingSword",
    "Sitting",
    "Special",
    "Menacing",
    "LeaningOut",
)


def _end(name):
    pair = name.removeprefix("Transition")
    return _END.get(
        pair, next((state for state in _STATES if pair.endswith(state)), None)
    )


def _gap(actor, tracks, k, rest, j, zoom):
    m = actor.transforms({key: v[k] for key, v in tracks.items()})
    n = actor.transforms({key: v[j] for key, v in rest.items()})
    ids = [
        actor.names[name]
        for name in ("LeftHand", "RightHand", "Head", "LeftToeBase", "RightToeBase")
        if name in actor.names
    ]
    delta = (m - n)[:, :3, 3]
    return (
        np.max(np.linalg.norm(delta[ids] - delta[actor.names["Hips"]], axis=1)) * zoom
    )


def _anchor(bank, action, tracks, k, rest, j, agreement):
    # The guards adjust their footing before turning the pole. Preserve
    # their grip instead of transferring an unrelated upper body twist.
    guard = bank.startswith("Guard ") and action in (
        "TransitionRaisingSword",
        "TransitionLoweringSword",
    )
    planted = (
        bank.startswith("Soldier B") and action == "TransitionWaitingAlertedLeaningOut"
    )
    for key in tracks.keys() & rest.keys():
        name, kind = key
        leg = name.endswith(("Leg", "ToeBase", "Foot"))
        if guard and not leg:
            continue
        if planted and leg:
            continue
        fraction = 1.0
        if guard:
            fraction = 0.48
        elif (
            bank == "MerryManBow" and action == "TransitionWaitingSwordMenacing" and leg
        ):
            fraction = 0.62
        elif agreement < 0.90 and action.endswith(
            ("RunningUpright", "RunningAlerted", "WalkingCrouched")
        ):
            fraction = 0.55
        if fraction == 1:
            tracks[key][k] = rest[key][j]
            continue
        v = tracks[key][k]
        target = rest[key][j]
        if kind == "rotation" and v @ target < 0:
            target = -target
        value = v + fraction * (target - v)
        if kind == "rotation":
            value /= np.linalg.norm(value)
        tracks[key][k] = value


def _repair(bank, clip, actor, tracks, original):
    zoom = height(bank) / np.ptp(actor.v[:, 1])
    last = len(clip.extras["frames"]) - 1
    clips = {c.name: c for c in actor.a.animations}
    for incoming, source in ((True, _START.get(clip.name)), (False, _end(clip.name))):
        if source not in clips:
            continue
        ref = clips[source]
        rest = tracks_for(actor, ref)
        k, j = (0, len(ref.extras["frames"]) - 1) if incoming else (last, 0)
        if _gap(actor, tracks, k, rest, j, zoom) <= 10:
            continue
        a, b = (ref, clip) if incoming else (clip, ref)
        agreement = _overlap(bank, a.extras["actionId"], b.extras["actionId"])
        if agreement < 0.82 and not (
            bank == "RobinHood"
            and clip.name == "TransitionClimbingLadderDownWaitingUpright"
            and not incoming
        ):
            continue
        _anchor(bank, clip.name, tracks, k, rest, j, agreement)
        if (
            bank.startswith("Soldier B")
            and clip.name == "TransitionWaitingAlertedLeaningOut"
            and not incoming
        ):
            # Start the forward weight transfer while the sword is coming
            # around. The torso advances ten sprite pixels into the lean.
            shift = (
                tracks["Hips", "translation"][k] - original["Hips", "translation"][k]
            )
            hip = actor.names["Hips"]
            before = actor.transforms({key: v[k - 1] for key, v in tracks.items()})
            tracks["Hips", "translation"][k - 1] += shift * 0.2
            after = actor.transforms({key: v[k - 1] for key, v in tracks.items()})
            tracks["Sword", "translation"][k - 1] += (
                after[hip, :3, 3] - before[hip, :3, 3]
            )


def select(bank, actions):
    actions = set(actions)
    sources = {
        a: {_START.get(a), _end(a)} & actions
        for a in actions
        if a.startswith("Transition")
    }
    targets = {a for a, refs in sources.items() if refs}
    return targets, _repair, tuple(sorted(set().union(*sources.values())))

"""Anchor a transition when its first sprite repeats the preceding pose."""

import numpy as np

from batches import height
from fidelity import embedded_frames, overlap, silhouette
from repair_cast import tracks_for
from repair_guards import VIEWER

# At an alerted ladder the starting posture differs from the ordinary
# approach, even though both animation names contain WaitingUpright.
_SOURCES = {
    "WaitingUpright": (
        "WaitingUprightClimbingLadderUp",
        "WaitingUprightWaitingUprightBored",
        "WaitingUprightWalkingUpright",
        "CrouchingDown",
        "RaisingSword",
        "EquipBow",
    ),
    "WaitingAlerted": (
        "WaitingUprightClimbingLadderUpAlerted",
        "WaitingUprightClimbingLadderDownAlerted",
        "WaitingAlertedRunningAlerted",
        "WaitingAlertedWaitingUpright",
        "WaitingAlertedWaitingUprightOfficer",
    ),
    "WaitingCrouched": (
        "WaitingCrouchedClimbingLadderDown",
        "WaitingCrouchedWalkingCrouched",
        "CrouchingUp",
    ),
    "WaitingSword": ("WaitingSwordParryingSword", "LoweringSword"),
    "LeaningOut": ("LeaningOutWaitingAlerted",),
    "ParryingSword": ("ParryingSwordWaitingSword",),
    "Menacing": ("MenacingWaitingSword",),
    "Sitting": ("SittingWaitingUpright",),
    "Special": ("SpecialWaitingUpright",),
}
_PREVIOUS = {
    "Transition" + name: source for source, names in _SOURCES.items() for name in names
}


def _overlap(bank, previous, transition, index=0):
    # Compare in sprite space, including origin. Recentering both images
    # would turn genuine changes of support into apparent matches.
    a = embedded_frames(VIEWER, bank, previous)
    b = embedded_frames(VIEWER, bank, transition)
    if len(a) != 16 or len(b) != 16:
        return 0
    scores = []
    for d, (left, right) in enumerate(zip(a, b, strict=True)):
        x, y, _ = left[-1]
        u, v, _ = right[index]
        m, size, _ = silhouette((VIEWER, bank, previous, d, len(left) - 1, x, y))
        n, count, _ = silhouette((VIEWER, bank, transition, d, index, u, v))
        common = overlap(m, n, int(u - x), int(v - y))
        scores.append(common / max(1, size + count - common))
    return np.mean(scores)


def _repair(bank, clip, actor, tracks, original):
    source = _PREVIOUS[clip.name]
    ref = next(c for c in actor.a.animations if c.name == source)
    rest = tracks_for(actor, ref)
    j = len(ref.extras["frames"]) - 1
    old = actor.transforms({key: v[j] for key, v in rest.items()})
    current = actor.transforms({key: v[0] for key, v in original.items()})
    relative = (current - old)[:, :3, 3]
    relative -= relative[actor.names["Hips"]].copy()
    ids = [
        actor.names[n]
        for n in ("Head", "LeftHand", "RightHand", "LeftToeBase", "RightToeBase")
        if n in actor.names
    ]
    gap = (
        np.max(np.linalg.norm(relative[ids], axis=1))
        * height(bank)
        / np.ptp(actor.v[:, 1])
    )
    if gap <= 10:
        return
    # Robin's feather and bow differ between the upright and ladder
    # drawings, but the feet still start together on the ground.
    robin = (
        bank in ("RobinHood", "RobinTown")
        and clip.name == "TransitionWaitingUprightClimbingLadderUp"
    )
    score = _overlap(bank, ref.extras["actionId"], clip.extras["actionId"])
    if score < (0.85 if robin else 0.95):
        return
    # A repeated drawing provides two keys over which to transfer weight.
    # Avoid moving the entire discontinuity to the second of those keys.
    repeated = (
        bank.startswith(("Soldier A", "Guard A"))
        and len(clip.extras["frames"]) >= 2
        and _overlap(bank, ref.extras["actionId"], clip.extras["actionId"], 1) >= 0.98
    )
    for key in tracks.keys() & rest.keys():
        start = rest[key][j]
        if not repeated:
            tracks[key][0] = start
            continue
        end = original[key][1]
        rotation = key[1] == "rotation"
        if rotation and start @ end < 0:
            end = -end
        # Retain the final bored key because it also anchors the next idle.
        fractions = (0.5,) if clip.name.endswith("UprightBored") else (1 / 3, 2 / 3)
        for k, t in enumerate(fractions):
            value = (1 - t) * start + t * end
            tracks[key][k] = value / np.linalg.norm(value) if rotation else value


def select(bank, actions):
    targets = {
        name for name, prev in _PREVIOUS.items() if name in actions and prev in actions
    }
    return targets, _repair, tuple(sorted({_PREVIOUS[name] for name in targets}))

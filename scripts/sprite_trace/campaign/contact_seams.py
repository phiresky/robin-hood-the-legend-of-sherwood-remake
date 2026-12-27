"""Fit transition endpoints against both neighboring actions and sprite hulls."""

import numpy as np
from batches import height
from motion_entry import _overlap
from motion_robin import _cloud, _register
from precision_entry import _START, _end
from refine_guards import setup
from repair_cast import tracks_for

_STARTS = {
    **_START,
    "TransitionRunningUprightWaitingUpright": "RunningUpright",
    "TransitionWaitingUprightRunningUpright": "WaitingUpright",
    "TransitionWaitingAlertedLeaningOut": "WaitingAlerted",
    "TransitionWaitingUprightClimbingWallUp": "WaitingUpright",
    "TransitionWaitingUprightSitting": "WaitingUpright",
}


def _edges(name):
    return _STARTS.get(name), (
        "WaitingUpright" if name == "TransitionUnequipBow" else _end(name)
    )


def select(bank, actions):
    if bank.startswith("Knight"):
        return set(), repair, ()
    actions = set(actions)
    refs = {
        name: set(_edges(name)) & actions
        for name in actions
        if name.startswith("Transition")
    }
    return (
        {name for name, neighbors in refs.items() if neighbors},
        repair,
        tuple(sorted(set().union(*refs.values()))),
    )


def _world(actor, tracks, k):
    return actor.transforms({key: values[k] for key, values in tracks.items()})


def repair(bank, clip, actor, tracks, original):
    refs = {c.name: c for c in actor.a.animations}
    zoom = height(bank) / np.ptp(actor.v[:, 1])
    ids = [
        actor.names[n]
        for n in ("LeftHand", "RightHand", "LeftToeBase", "RightToeBase", "Head")
    ]
    hips = actor.names["Hips"]
    for side, source in enumerate(_edges(clip.name)):
        if source not in refs:
            continue
        neighbor = refs[source]
        rest = tracks_for(actor, neighbor)
        k, j = (
            (len(clip.extras["frames"]) - 1, 0)
            if side
            else (0, len(neighbor.extras["frames"]) - 1)
        )
        target = _world(actor, rest, j)

        def distance(m, target=target):
            delta = (m - target)[:, :3, 3]
            return np.linalg.norm(delta[ids] - delta[hips], axis=1) * zoom

        initial = _world(actor, tracks, k)
        delta = distance(initial)
        gap = delta.max()
        if gap <= 9 or (
            bank == "MerryManBow" and clip.name == "TransitionWaitingSwordMenacing"
        ):
            continue
        first, last = (clip, neighbor) if side else (neighbor, clip)
        score = _overlap(bank, first.extras["actionId"], last.extras["actionId"])
        if score < 0.65 or (score < 0.90 and gap < 13):
            continue
        lower = delta.argmax() in (2, 3) and score < 0.9
        # Retain the movement between nonidentical keys. Fit enough of the
        # neighbor's posture to recover the intended side of a step or guard.
        amount = (
            np.clip(1 - 5 / gap, 0.45, 0.83)
            if score > 0.9
            else np.clip(1 - 7 / gap, 0.35, 0.72)
        )
        saved = {key: v[k].copy() for key, v in tracks.items()}
        for key in tracks.keys() & rest.keys():
            name, kind = key
            if lower and not name.endswith(("Leg", "ToeBase", "Foot")):
                continue
            if kind == "scale":
                continue
            start = saved[key]
            end = rest[key][j]
            if kind == "rotation" and end @ start < 0:
                end = -end
            q = start + amount * (end - start)
            tracks[key][k] = q / np.linalg.norm(q) if kind == "rotation" else q
        before = _world(actor, tracks, k)
        body, _ = _cloud(bank, clip.extras["actionId"], k)
        if len(body) > 100:
            _register(actor, tracks, k, body, setup(actor), zoom, False)
            # A stationary parry may use the opposite lead foot in its
            # neighboring clip. Keep both planted feet on their own marks.
            if "ParryingSword" in clip.name and bank == "MerryManC":
                for key, value in saved.items():
                    if key[0] == "Hips" or key[0].endswith(("Leg", "ToeBase", "Foot")):
                        tracks[key][k] = value
            after = _world(actor, tracks, k)
            # Keep each attachment with the wrist or torso nearest its pivot.
            nodes = [*ids[:2], hips, actor.names["Spine02"]]
            # Prop translations interpolate linearly. A wrist following a
            # rotating elbow traces an arc instead. Undo that difference too.
            linear = initial + amount * (target - initial)
            shifts = {}
            for (name, path), v in tracks.items():
                if path != "translation" or name == "Hips":
                    continue
                group = name
                if "string" in name.lower():
                    group = next(
                        (w for w in ("Bow", "Crossbow") if (w, path) in tracks), name
                    )
                if group not in shifts:
                    pivot = tracks[group, path][k]
                    basis = before if lower or (group, path) not in rest else linear
                    node = nodes[
                        np.argmin(np.linalg.norm(basis[nodes, :3, 3] - pivot, axis=1))
                    ]
                    shifts[group] = after[node, :3, 3] - basis[node, :3, 3]
                v[k] += shifts[group]
        if distance(_world(actor, tracks, k)).max() > gap - 1:
            for key, v in saved.items():
                tracks[key][k] = v

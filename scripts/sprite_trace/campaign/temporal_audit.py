"""Audit every sampled campaign pose and known neighboring action boundary.

Run with python -m scripts.sprite_trace.campaign.temporal_audit MODELS OUTPUT.
Frame indices are zero-based. Angles use shortest local joint rotations.
Ground drift estimates assume normal speed, fixed heading and no collision.
A low toe or hoof can still be intentionally swinging. Use these measurements
to prioritize visual inspection, never to automatically reject a clip.
"""

import argparse
import csv
from pathlib import Path

import numpy as np
from scripts.third_person.actors import Model, animation

from .batches import height, reference_height

# Canonical neighbors where the transition name omits one or both postures.
POSTURES = {
    "CrouchingDown": ("WaitingUpright", "WaitingCrouched"),
    "CrouchingUp": ("WaitingCrouched", "WaitingUpright"),
    "RaisingSword": ("WaitingUpright", "WaitingSword"),
    "LoweringSword": ("WaitingSword", "WaitingUpright"),
    "RaisingBow": ("AimingWithBow", "AimingWithBowUp"),
    "LoweringBow": ("AimingWithBowUp", "AimingWithBow"),
    "EquipBow": ("WaitingUpright", "TransitionLoadingBow"),
    "LoadingBow": ("TransitionEquipBow", "AimingWithBow"),
    "UnloadBow": ("AimingWithBow", "TransitionUnequipBow"),
    "UnequipBow": ("TransitionUnloadBow", "WaitingUpright"),
    "RaisingBowLeaningOut": ("AimingWithBowLeaningOut", "AimingWithBow"),
    "LoweringBowLeaningOut": ("AimingWithBow", "AimingWithBowLeaningOut"),
    "WaitingAlertedWaitingUprightOfficer": ("WaitingAlerted", "WaitingUpright"),
    "SleepingWaitingUpright": ("SleepingUpright", "WaitingUpright"),
    "WaitingUprightHelpingClimbing": ("WaitingUpright", "WaitingHelpingClimbing"),
    "HelpingClimbingWaitingUpright": ("WaitingHelpingClimbing", "WaitingUpright"),
    "ClimbingLadderUpWaitingUprightAlerted": (
        "ClimbingLadderUpAlerted",
        "WaitingAlerted",
    ),
    "ClimbingLadderDownWaitingUprightAlerted": (
        "ClimbingLadderDownAlerted",
        "WaitingAlerted",
    ),
    "WaitingUprightClimbingLadderUpAlerted": (
        "WaitingAlerted",
        "ClimbingLadderUpAlerted",
    ),
    "WaitingUprightClimbingLadderDownAlerted": (
        "WaitingAlerted",
        "ClimbingLadderDownAlerted",
    ),
}


def neighbors(name, names, bank=""):
    if not name.startswith("Transition"):
        return None, None
    pair = name.removeprefix("Transition")
    # These banks reuse the upright frame at the outer ends of the lean.
    # Officers use their alert pose despite having the same clip names.
    if pair in ("WaitingAlertedLeaningOut", "LeaningOutWaitingAlerted") and (
        bank.rstrip("0123456789")
        in {"Archer", "Crossbowman", "Guard A", "Guard B", "Soldier A", "Soldier B"}
    ):
        pair = pair.replace("WaitingAlerted", "WaitingUpright")
    if pair.endswith("Anonymous") and pair[:-9] in POSTURES:
        a, b = (state + "Anonymous" for state in POSTURES[pair[:-9]])
    elif pair in POSTURES:
        a, b = POSTURES[pair]
    else:
        # Some banks only contain one side of a transition. Preserve the
        # measurement on that side and leave the unknown endpoint empty.
        pair = pair.removesuffix("Crenel")
        a = max((n for n in names if pair.startswith(n)), key=len, default=None)
        b = max((n for n in names if pair.endswith(n)), key=len, default=None)
    return a if a in names else None, b if b in names else None


def angles(q, r):
    # q and -q represent the same orientation.
    dot = np.abs(np.sum(q * r, axis=-1))
    return np.degrees(2 * np.arccos(np.clip(dot, 0, 1)))


def travel(action):
    if action.startswith("StrafingRight"):
        return -1, 0
    if action.startswith("StrafingLeft"):
        return 1, 0
    if action.startswith("WalkingBackwards"):
        return 0, -1
    if action.startswith(("Walking", "Running", "TransitionCharging")):
        return 0, 1
    return None


def peak(values, names):
    if not values.size:
        return None, None, None
    i, j = np.unravel_index(values.argmax(), values.shape)
    return round(float(values[i, j]), 3), names[j], i


def poses(model):
    clips = {c["name"]: c for c in model.doc["animations"]}
    actions = {
        n: {"id": c["extras"]["actionId"], "poses": len(c["extras"]["frames"])}
        for n, c in clips.items()
    }
    spans, _, world = animation(model, actions)
    rotation = np.array(
        [node.get("rotation", [0, 0, 0, 1]) for node in model.nodes], float
    )
    q = np.broadcast_to(rotation, (*world.shape[:2], 4)).copy()
    ranges = {}
    for name, c in clips.items():
        span = spans[actions[name]["id"]]
        ranges[name] = span
        times = model.get(c["samplers"][0]["input"]).ravel()
        ticks = np.array([f[0] + 1 for f in c["extras"]["frames"]])
        if not np.allclose(np.diff(times), ticks / 25, atol=2e-6):
            raise ValueError(f"{name}: mismatched key durations")
        for ch in c["channels"]:
            if ch["target"]["path"] == "rotation":
                values = model.get(c["samplers"][ch["sampler"]]["output"])
                q[span, ch["target"]["node"]] = values[:-1]
    q = q[:, model.skin["joints"]]
    q /= np.linalg.norm(q, axis=-1, keepdims=True)
    if not np.isfinite(q).all() or not np.isfinite(world).all():
        raise ValueError("Invalid pose")
    return clips, ranges, q, world[:, :, :3, 3]


def audit(path):
    model = Model(path)
    clips, spans, q, p = poses(model)
    nodes = [n["name"] for n in model.nodes]
    joints = [nodes[i] for i in model.skin["joints"]]
    feet = [n for n in nodes if n.endswith("Hoof")] or [
        n for n in nodes if n.endswith("ToeBase")
    ]
    markers = ["Head", "Hips", "LeftHand", "RightHand", *feet]
    primitive = model.doc["meshes"][0]["primitives"][0]
    px = height(path.stem) / reference_height(
        model.doc["asset"].get("extras"),
        np.ptp(model.get(primitive["attributes"]["POSITION"])[:, 1]),
    )
    points = p[:, [nodes.index(n) for n in markers]] * px
    toes = points[:, 4:]
    standing = spans.get("WaitingUpright")
    floor = np.median(toes[standing, :, 1], axis=0) if standing else None
    for name, c in clips.items():
        span = spans[name]
        count = span.stop - span.start
        meta = c["extras"]
        loop = meta["loop"]
        start = np.arange(span.start, span.stop if loop else span.stop - 1)
        end = np.where(start + 1 == span.stop, span.start, start + 1)
        changes = angles(q[start], q[end])
        angle, joint, key = peak(changes, joints)
        frames = np.asarray(meta["frames"])
        ticks = frames[: len(start), 0] + 1
        speed, fast, step = peak(changes / ticks[:, None], joints)
        row = {
            "bank": path.stem,
            "action": name,
            "poses": count,
            "loop": int(loop),
            "max_deg": angle,
            "joint": joint,
            "frame": key,
            "max_deg_per_tick": speed,
            "fast_joint": fast,
            "fast_frame": step,
        }
        if loop:
            seam(row, "loop", q, points, joints, markers, span.stop - 1, span.start)
        before, after = neighbors(name, spans, path.stem)
        row.update(previous=before, following=after)
        if before:
            seam(
                row,
                "entry",
                q,
                points,
                joints,
                markers,
                spans[before].stop - 1,
                span.start,
            )
        if after:
            seam(
                row,
                "exit",
                q,
                points,
                joints,
                markers,
                span.stop - 1,
                spans[after].start,
            )
        axis = travel(name)
        if floor is not None and (axis or not frames[:, 1].any()):
            # Distance is applied when entering the destination sprite, once
            # per key even when that key lasts more than one simulation tick.
            advance = frames[end - span.start, 1, None] * np.array(axis or (0, 0))
            contact = (np.abs(toes[start, :, 1] - floor) <= 1.25) & (
                np.abs(toes[end, :, 1] - floor) <= 1.25
            )
            row["contacts"] = int(contact.sum())
            if contact.any():
                delta = (toes[end] - toes[start])[:, :, [0, 2]] + advance[:, None, :]
                slip = np.linalg.norm(delta, axis=2)
                drift, foot, k = peak(np.where(contact, slip, -1), feet)
                row.update(
                    drift_px=drift,
                    foot=foot,
                    drift_frame=k,
                    mean_drift_px=round(float(slip[contact].mean()), 3),
                )
        yield row


def seam(row, label, q, points, joints, markers, a, b):
    angle, bone, _ = peak(angles(q[a], q[b])[None, :], joints)
    delta = points[b] - points[a]
    shift, marker, _ = peak(np.linalg.norm(delta, axis=1)[None, :], markers)
    # A ladder or teammate can change the support height between actions.
    # Record both the raw displacement and the part remaining above the hips.
    rel, which, _ = peak(
        np.linalg.norm(delta - delta[markers.index("Hips")], axis=1)[None, :], markers
    )
    row[label + "_relative_px"] = rel
    row[label + "_relative_marker"] = which
    row.update(
        {
            label + "_deg": angle,
            label + "_joint": bone,
            label + "_px": shift,
            label + "_marker": marker,
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("banks", nargs="*")
    args = parser.parse_args()
    files = [args.models / (b + ".glb") for b in args.banks] or sorted(
        args.models.glob("*.glb")
    )
    if not files:
        parser.error("No GLBs")
    rows = []
    for path in files:
        rows.extend(audit(path))
        print(path.stem, len(rows), flush=True)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("w", newline="") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=dict.fromkeys(k for r in rows for k in r)
        )
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

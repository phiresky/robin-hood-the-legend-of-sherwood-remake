"""Balance sharp changes in joint rotation without changing limb endpoints."""

import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import frame_audit
import motion_brace
import motion_entry
import motion_john
import motion_loop
import motion_slide
from finish_cast import run_pass
from motion_search import _ease_roll
from motion_twist import relax
from review_cast import bake_edits, group, metrics


def peak(tracks, keys, n):
    def angle(key):
        rotations = Rotation.from_quat(tracks[key, "rotation"][:n])
        return np.rad2deg((rotations[:-1].inv() * rotations[1:]).magnitude()).max()

    return max(angle(key) for key in keys)


def balance(actor, tracks, n):
    if n < 3:
        return
    for side in ("Left", "Right"):
        keys = [side + part for part in ("Arm", "ForeArm", "Hand")]
        if not all((key, "rotation") in tracks for key in keys):
            continue
        before = peak(tracks, keys, n)
        if before < 145:
            continue
        candidate = {(key, "rotation"): tracks[key, "rotation"].copy() for key in keys}
        _ease_roll(actor, candidate, sides=(side,))
        if peak(candidate, keys, n) < before - 4:
            tracks.update(candidate)
    for parent, child in (
        ("Spine02", "Spine01"),
        ("neck", "Head"),
        ("LeftLeg", "LeftFoot"),
        ("RightLeg", "RightFoot"),
    ):
        if not all((key, "rotation") in tracks for key in (parent, child)):
            continue
        if peak(tracks, (parent, child), n) < 150:
            continue
        if actor.nodes[actor.names[parent]].children != [actor.names[child]]:
            continue
        relax(
            tracks[parent, "rotation"][:n],
            tracks[child, "rotation"][:n],
            actor.nodes[actor.names[child]].translation,
        )


def recolor(bank, root):
    """Refresh all views for the new material, including unchanged actions."""
    from motion_dress import prepare

    model = root / "models" / (bank + ".glb")
    candidate = model.with_suffix(".material.glb")
    prepare(bank, model, candidate)
    folder = root / "patch" / f"Cast {bank}.rhs.d"
    report = root / "after" / (bank + ".csv")
    old = group(report)
    bake_edits(bank, folder, candidate, folder, old, "dress")
    trial = root / "proposed" / report.name
    frame_audit.measure(bank, folder, Path("CastViewer"), trial)
    updated = group(trial)
    if updated != old:
        raise ValueError(f"{bank}: material changed the pose audit")
    candidate.replace(model)
    before = group(root / "before" / report.name)
    decisions = root / "decisions" / report.name
    with decisions.open() as stream:
        header = next(csv.reader(stream))
    with decisions.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        for action, rows in updated.items():
            n = len({r[2] for r in rows})
            scores = zip(metrics(before[action]), metrics(rows), strict=True)
            writer.writerow([action, 1, n, *(v for pair in scores for v in pair)])


def run(bank, prior, root):
    with (prior / "temporal.csv").open() as stream:
        rows = [r for r in csv.DictReader(stream) if r["bank"] == bank]
    if not rows:
        raise ValueError(f"No temporal audit for {bank}")
    flagged = {r["action"] for r in rows if float(r["max_deg"] or 0) > 150}
    entries = {r["action"] for r in rows if float(r["entry_relative_px"] or 0) > 10}

    def select(bank, actions):
        hooks = {}
        references = set()
        for module in (
            motion_entry,
            motion_slide,
            motion_loop,
            motion_john,
            motion_brace,
        ):
            targets, callback, refs = module.select(bank, actions)
            if module is motion_entry:
                targets = targets & entries
            if targets:
                references.update(refs)
                for action in targets:
                    hooks.setdefault(action, []).append(callback)

        def repair(bank, clip, actor, tracks, original):
            for callback in hooks.get(clip.name, []):
                callback(bank, clip, actor, tracks, original)
            balance(actor, tracks, len(clip.extras["frames"]))

        return flagged | hooks.keys(), repair, tuple(sorted(references))

    run_pass(bank, prior, root, "fluid", select)
    if bank == "MarianneWedding":
        recolor(bank, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        run(bank, args.prior, args.root)

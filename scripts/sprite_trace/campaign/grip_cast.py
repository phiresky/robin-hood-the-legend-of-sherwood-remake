"""Refine hand contact, neighboring transitions and foot plants on a campaign snapshot."""

import argparse
import csv
import json
import shutil
from collections import defaultdict
from pathlib import Path

import weapon_audit
from finish_cast import run_pass
from precision_cast import appearance

from scripts.sprite_trace.campaign.temporal_audit import audit

DATA = weapon_audit.ROOT / "datadirs/fullgame_gog_hackable/Data"


def select(bank, actions):
    import contact_blades
    import contact_fall
    import contact_ground
    import contact_hero
    import contact_plant
    import contact_range
    import contact_seams
    import contact_staff

    hooks = defaultdict(list)
    refs = set()
    for module in (
        contact_blades,
        contact_hero,
        contact_range,
        contact_staff,
        contact_ground,
        contact_fall,
        contact_seams,
        contact_plant,
    ):
        targets, hook, sources = module.select(bank, actions)
        refs.update(sources)
        for action in targets:
            hooks[action].append(hook)

    def apply(bank, clip, actor, tracks, original):
        for callback in hooks[clip.name]:
            callback(bank, clip, actor, tracks, original)

    return set(hooks), apply, tuple(sorted(refs))


def classify(old, new):
    """Treat a new large discontinuity as a veto, even if another metric improved."""
    better = False
    for field, limit in (
        ("drift_px", 10),
        ("max_deg", 150),
        ("loop_relative_px", 10),
        ("entry_relative_px", 10),
        ("exit_relative_px", 10),
    ):
        a = float(old.get(field) or 0)
        b = float(new.get(field) or 0)
        if b > max(limit, a + 0.1):
            return False
        if a - b > (5 if field == "max_deg" else 0.4):
            better = True
    return True if better else None


def contact(old, new):
    """Compare like-for-like props and avoid treating a stowed prop as a loose grip."""
    better = False
    for key in old.keys() & new.keys():
        a, b = old[key], new[key]
        if a.get("attachment") == "hand" and b.get("attachment") == "check_gap":
            return False
        if (
            a.get("attachment") in ("hand", "check_gap")
            and b.get("attachment") == "hand"
        ):
            better |= float(a["grip_gap_px"]) - float(b["grip_gap_px"]) > 0.5
        if a.get("mean_gap_px") and b.get("mean_gap_px"):
            before, after = float(a["mean_gap_px"]), float(b["mean_gap_px"])
            if after > max(6, before + 1):
                return False
            better |= before - after > 0.5
    return True if better else None


def by_action(rows):
    groups = defaultdict(dict)
    for row in rows:
        groups[row["action"]][int(row["frame"]), row.get("weapon") or ""] = row
    return groups


def screen(candidate, prior):
    bank = candidate.stem
    changed = json.loads(candidate.with_suffix(".json").read_bytes())
    if not changed:
        return {}
    with (prior / "temporal.csv").open() as f:
        baseline = {r["action"]: r for r in csv.DictReader(f) if r["bank"] == bank}
    with (prior / "checks" / (bank + ".csv")).open() as f:
        old = by_action(csv.DictReader(f, fieldnames=weapon_audit.FIELDS))
    _, rows = weapon_audit.audit(
        (candidate, Path("CastViewer/assets"), DATA), only=changed
    )
    fresh = by_action(rows)
    decisions = {}
    for row in audit(candidate):
        name = row["action"]
        old_pose = baseline[name]
        verdict = classify(old_pose, row)
        if name not in changed:
            if verdict is False:
                for field, neighbor in (
                    ("entry_relative_px", "previous"),
                    ("exit_relative_px", "following"),
                ):
                    action = old_pose.get(neighbor)
                    if action in changed and float(row.get(field) or 0) > max(
                        10, float(old_pose.get(field) or 0) + 0.1
                    ):
                        decisions[action] = False
            continue
        grip = contact(old[name], fresh[name])
        if False in (grip, verdict):
            decisions[name] = False
        elif True in (grip, verdict):
            decisions.setdefault(name, True)
    return decisions


def run(bank, prior, root, calibrated=()):
    import contact_shape

    run_pass(bank, prior, root, "grip", select, screen=lambda path: screen(path, prior))
    if bank in contact_shape.BANKS or bank in calibrated:
        report = root / "decisions" / (bank + ".csv")
        motion = root / "motion-decisions"
        motion.mkdir(exist_ok=True)
        shutil.copyfile(report, motion / report.name)
        prepare = (
            contact_shape.prepare
            if bank in contact_shape.BANKS
            else lambda _, src, dst: shutil.copyfile(src, dst)
        )
        appearance(
            bank,
            root,
            prepare,
            style="calibrated" if bank in calibrated else "sharp",
            prefix="griplook",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--calibrated", action="append", default=[])
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    for bank in args.banks:
        run(bank, args.prior, args.root, args.calibrated)

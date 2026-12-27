"""Combine specialist fits, check temporal regressions and rebake changed surfaces."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import frame_audit
import precision_blade
import precision_entry
import precision_feet
import precision_hero
import precision_look
import precision_noble
import precision_pole
import precision_range
import precision_ranged_turn
import precision_shield
import precision_turn
from finish_cast import run_pass
from review_cast import bake_edits, group, metrics

from scripts.sprite_trace.campaign.temporal_audit import audit


def select(bank, actions, baseline):
    hooks = defaultdict(list)
    refs = set()
    for module in (
        precision_blade,
        precision_hero,
        precision_noble,
        precision_pole,
        precision_range,
        precision_shield,
        precision_feet,
        precision_entry,
        precision_turn,
    ):
        targets, hook, sources = module.select(bank, actions)
        if module is precision_range:
            corrected, adjust, extra = precision_ranged_turn.select(bank, actions)
            for name in corrected:
                hooks[name].append(adjust)
            refs.update(extra)
            targets = targets - corrected
        if module is precision_entry:
            targets = {
                a
                for a in targets
                if max(
                    float(baseline[a][f"{edge}_relative_px"] or 0)
                    for edge in ("entry", "exit")
                )
                > 10
            }
        if targets:
            refs.update(sources)
            for name in targets:
                hooks[name].append(hook)

    def apply(bank, clip, actor, tracks, original):
        callbacks = hooks[clip.name]
        if bank == "Trainer":
            # Anchor the body before placing the low buckler. Otherwise the
            # ladder approach inherits the previous high guard.
            callbacks = sorted(callbacks, key=lambda f: f is precision_noble.repair)
        for callback in callbacks:
            callback(bank, clip, actor, tracks, original)

    return set(hooks), apply, tuple(sorted(refs))


def regressions(candidate, baseline):
    """Stop a corrected boundary from merely shifting a snap one frame later."""
    changed = json.loads(candidate.with_suffix(".json").read_bytes())
    reject = {}
    if not changed:
        return reject
    for row in audit(candidate):
        name = row["action"]
        if name not in changed:
            continue
        prior = baseline[name]
        for field, limit in (
            ("drift_px", 10),
            ("max_deg", 150),
            ("loop_relative_px", 10),
        ):
            old = float(prior[field] or 0)
            new = float(row.get(field) or 0)
            if new > max(limit, old + 0.1):
                print("Reject", candidate.stem, name, field, old, new, flush=True)
                reject[name] = False
    return reject


def appearance(
    bank, root, prepare=precision_look.prepare, *, style="sharp", prefix="surface"
):
    model = root / "models" / (bank + ".glb")
    candidate = model.with_suffix(".appearance.glb")
    prepare(bank, model, candidate)
    report = root / "after" / (bank + ".csv")
    folder = root / "patch" / f"Cast {bank}.rhs.d"
    before = group(root / "before" / report.name)
    bake_edits(bank, folder, candidate, folder, before, prefix, style=style)
    frame_audit.measure(bank, folder, Path("CastViewer"), report)
    after = group(report)
    if before.keys() != after.keys():
        raise ValueError(f"{bank} lost clips during rebake")
    with (root / "decisions" / report.name).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "action",
                "accepted",
                "poses",
                "iou0",
                "iou1",
                "extent0",
                "extent1",
                "max0",
                "max1",
            ]
        )
        for action, rows in after.items():
            n = len({r[2] for r in rows})
            scores = zip(metrics(before[action]), metrics(rows), strict=True)
            writer.writerow([action, 1, n, *(v for pair in scores for v in pair)])
    candidate.replace(model)


def run(bank, prior, root):
    with (prior / "temporal.csv").open() as stream:
        baseline = {
            row["action"]: row for row in csv.DictReader(stream) if row["bank"] == bank
        }
    if not baseline:
        raise ValueError(f"No temporal baseline for {bank}")
    run_pass(
        bank,
        prior,
        root,
        "precision",
        lambda b, a: select(b, a, baseline),
        screen=lambda candidate: regressions(candidate, baseline),
    )
    if bank in precision_look.BANKS:
        appearance(bank, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    for bank in args.banks:
        run(bank, args.prior, args.root)

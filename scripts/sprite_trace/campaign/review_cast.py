"""Re-render proposed clips and compare every facing to the matching source frame."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import frame_audit
import numpy as np
from carryfit import subset
from fastbake import STYLES, Fast, height
from PIL import Image
from repair_cast import save


def bake_edits(
    bank,
    base,
    candidate,
    rendered,
    changed,
    prefix="fit",
    *,
    style="sharp",
    transform=None,
):
    model, doc = subset(candidate, tuple(changed))
    raster = Fast(bank, height(bank), 1, model=model, style=STYLES[style])
    raw = json.loads((base / "manifest.json").read_bytes())
    profile = raw["profiles"][0]
    groups = defaultdict(list)
    for row in profile["rows"]:
        groups[row["action"]].append(row)
    images = rendered / "frames"
    images.mkdir(parents=True, exist_ok=True)
    poses = {}
    for action in changed:
        rows = groups[action]
        n = max(len(row["frames"]) for row in rows)
        for k, matrix in enumerate(raster.matrices(action, n)):
            key = matrix[raster.used].tobytes()
            if key not in poses:
                views = []
                for d, (rgb, w, h, x, y) in enumerate(raster.render(matrix)):
                    if transform is not None:
                        rgb, w, h, x, y = transform((rgb, w, h, x, y))
                    file = f"{prefix}-{len(poses)}-{d}.png"
                    Image.frombytes("RGB", (w, h), rgb).save(
                        images / file, compress_level=1
                    )
                    views.append((file, x, y))
                poses[key] = views
            for row in rows:
                if k < len(row["frames"]):
                    file, x, y = poses[key][row["direction"] % 16]
                    row["frames"][k].update(
                        file=file,
                        offset_x=profile["center_x"] + x,
                        offset_y=profile["center_y"] + y,
                    )
    (rendered / "manifest.json").write_text(json.dumps(raw))
    return model, doc, raw


def group(path):
    groups = defaultdict(list)
    with path.open() as stream:
        for row in csv.reader(stream):
            if row[0] != "action":
                groups[row[0]].append(row)
    return groups


def metrics(rows):
    a = np.array([r[3:7] for r in rows], dtype=float)
    return np.average(a[:, 1:], weights=a[:, 0], axis=0)


def review(bank, models, root, force=None, prefix="fit"):
    filename = bank + ".glb"
    folder = f"Cast {bank}.rhs.d"
    base = root / "base" / folder
    rendered = root / "patch" / folder
    candidate = root / "candidate" / filename
    changed = json.loads(candidate.with_suffix(".json").read_bytes())
    before = group(root / "before" / (bank + ".csv"))
    decisions = []
    accepted = set()
    if changed:
        model, doc, raw = bake_edits(bank, base, candidate, rendered, changed, prefix)
        proposed = root / "proposed" / (bank + ".csv")
        frame_audit.measure(bank, rendered, Path("CastViewer"), proposed, changed)
        trial = group(proposed)
        for action in changed:
            left, right = before[action], trial[action]
            if [r[:4] for r in left] != [r[:4] for r in right] or not left:
                raise ValueError(f"{bank}/{action}: frame mismatch")
            i, e, m = metrics(left)
            j, f, n = metrics(right)
            # Favor readable silhouettes and long implements. Decide on a
            # whole clip so frames never oscillate between two unrelated fits.
            keep = j >= i - 0.012 and (j - i) + 0.008 * (e - f) + 0.003 * (m - n) >= 0
            # Motion changes can alter the outline of a sleeve while leaving
            # the hand fixed. Bound the loss in overlap and both edge scores.
            if prefix in ("fluid", "precision"):
                keep |= j >= i - 0.005 and f <= e + 0.12 and n <= m + 0.3
            # A subpixel shaft can improve contact even if its raster lands
            # one pixel beside the original. Limit the tolerance to extraction.
            if prefix == "motion" and action.startswith("ExtractingArrow"):
                keep |= j >= i - 0.003 and f <= e + 0.2 and n <= m + 0.5
            # A planted stride can lose a fraction of a silhouette pixel
            # while the foot stops sliding. Bound both edge regressions.
            if (
                prefix == "motion"
                and action in {"WalkingUpright", "RunningUpright", "WalkingCrouched"}
                and bank != "Scatlock"
            ):
                keep |= j >= i - 0.003 and f <= e + 0.12 and n <= m + 0.35
            if prefix == "motion" and bank.startswith("Archer"):
                from motion_turn import ACTIONS

                # Prefer the continuous elbow path over a near half-turn.
                if action in ACTIONS:
                    keep |= j >= i - 0.004 and n <= m + 0.1
            # Tuck reaches through his robe in these two fits. A projected
            # weapon alone cannot detect that collision.
            if (
                prefix == "fit"
                and bank == "Friar Tuck"
                and action
                in (
                    "StrikingRightSmalltalk",
                    "StrikingLowRightSmalltalk",
                )
            ):
                keep = False
            if prefix == "grip" and force and force.get(action):
                # Allow small silhouette costs for measured contact improvements.
                keep |= j >= i - 0.008 and f <= e + 0.18 and n <= m + 0.5
            elif force and action in force:
                keep = force[action]
            decisions.append(
                [action, int(keep), len(changed[action]), i, j, e, f, m, n]
            )
            if keep:
                accepted.add(action)
        if prefix in ("joint", "grip"):
            from sequence_pair import coherent_actions

            accepted = coherent_actions(accepted, changed)
            for decision in decisions:
                decision[1] = int(decision[0] in accepted)
        _, original = subset(models / filename, ())
        for idx, clip in enumerate(doc["animations"]):
            if clip["name"] not in accepted:
                doc["animations"][idx] = original["animations"][idx]
        save(root / "models" / filename, doc, model.data)
        old = json.loads((base / "manifest.json").read_bytes())
        for row, prior in zip(
            raw["profiles"][0]["rows"], old["profiles"][0]["rows"], strict=True
        ):
            if row["action"] not in accepted:
                row.update(prior)
        (rendered / "manifest.json").write_text(json.dumps(raw))
    else:
        (root / "models").mkdir(exist_ok=True)
        (root / "models" / filename).write_bytes((models / filename).read_bytes())
    for name in ("after", "decisions"):
        (root / name).mkdir(exist_ok=True)
    with (root / "after" / (bank + ".csv")).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(frame_audit.HEADER)
        for action, rows in before.items():
            writer.writerows(trial[action] if action in accepted else rows)
    with (root / "decisions" / (bank + ".csv")).open("w", newline="") as stream:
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
        writer.writerows(decisions)
    print(
        bank, len(accepted), "of", len(changed), "proposed clips accepted", flush=True
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--overrides", type=Path)
    args = parser.parse_args()
    overrides = json.loads(args.overrides.read_text()) if args.overrides else {}
    for bank in args.banks:
        review(bank, args.models, args.root, overrides.get(bank))

"""Summarize exhaustive pixel counts without giving transparent pixels credit."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from reconstruct_pixels import FIELDS, index


def metrics(values):
    both, missing, extra, exact, reduced, error, shadow, area, visible = values
    union = both + missing + extra

    def pct(a, b):
        return 100 * a / b if b else None

    return {
        "iou": pct(both, union),
        "exact": pct(exact, union),
        "exact565": pct(reduced, union),
        "visible_exact": pct(exact + area - shadow, visible),
        "mae": error / (3 * both) if both else None,
        "missing": missing,
        "extra": extra,
        "shadow_error": pct(shadow, area),
    }


def check_package(bank, before, after, accepted):
    """Check release decisions on decoded, anchored PNGs including color keys."""
    if not accepted:
        if before != after:
            raise ValueError(f"{bank}: rejected bank changed during packaging")
        return

    def scores(row):
        common, missing, extra, _, _, rgb, shadow, area, _ = row
        union = max(1, common + missing + extra)
        return (
            (missing + extra + rgb / 765) / union,
            common / union,
            rgb / max(1, common),
            shadow / max(1, area),
        )

    loss, overlap, color, shadow = scores(before)
    new_loss, new_overlap, new_color, new_shadow = scores(after)
    if (
        new_loss >= loss
        or new_overlap < overlap
        or new_color > color
        or new_shadow > shadow
    ):
        raise ValueError(f"{bank}: packaged sprites fail the inverse release checks")


def summarize(root):
    records = []
    banks = []
    total = [0] * (2 * len(FIELDS))
    count = 0
    perfect = inherited = better = worse = 0
    for path in sorted((root / "pixels").glob("*.csv")):
        decisions = root / "results" / (path.stem + ".bake.json")
        log = json.loads(decisions.read_bytes()) if decisions.exists() else {}
        clips = defaultdict(list)
        with path.open() as stream:
            reader = csv.reader(stream)
            fields = next(reader)
            if fields[4:] != [p + k for p in ("prior_", "current_") for k in FIELDS]:
                raise ValueError(f"{path}: unexpected audit schema")
            for action, d, k, t, *raw in reader:
                row = list(map(int, raw))
                clips[action].append((int(d), int(k), row))
        bank = [0] * len(total)
        for action, entries in clips.items():
            n = len(entries)
            count += n
            values = list(map(sum, zip(*(r for _, _, r in entries), strict=True)))
            if action == "WaitingHidden":
                inherited += n
            else:
                bank = [a + b for a, b in zip(bank, values, strict=True)]

            # Rank a frame by the fraction of foreground that is missing or
            # extra, plus normalized absolute color residual on the overlap.
            def loss(v):
                both, missing, extra, _, _, error, *_ = v
                return (missing + extra + error / 765) / max(1, both + missing + extra)

            d, k, worst = max(entries, key=lambda r: loss(r[2][9:]))
            regression = [None, None, 0.0]
            if action != "WaitingHidden":
                for view, key, row in entries:
                    old, new = loss(row[:9]), loss(row[9:])
                    better += new < old
                    worse += new > old
                    if new - old > regression[2]:
                        regression = [view, key, new - old]
            perfect += action != "WaitingHidden" and sum(
                r[10] + r[11] + r[15] == 0 and r[9] == r[12] for _, _, r in entries
            )
            motion = None
            if "clips" in log:
                motion = (
                    log["clips"][action]["reason"]
                    if log["accepted"]
                    else "bank retained"
                )
            records.append(
                [
                    path.stem,
                    action,
                    n,
                    d,
                    k,
                    round(loss(worst[9:]) * 100, 3),
                    metrics(values[:9]),
                    metrics(values[9:]),
                    motion,
                    *regression[:2],
                    round(regression[2] * 100, 6),
                ]
            )
        if "shadow" in log.get("candidate", {}):
            check_package(path.stem, bank[:9], bank[9:], log["accepted"])
        total = [a + b for a, b in zip(total, bank, strict=True)]
        banks.append(
            [
                path.stem,
                sum(map(len, clips.values())),
                metrics(bank[:9]),
                metrics(bank[9:]),
            ]
        )
    if not banks:
        raise ValueError("No complete pixel tables")
    stats = {
        "banks": len(banks),
        "clips": len(records),
        "frames": count,
        "perfect": perfect,
        "motion_kept": sum(r[8] == "" for r in records),
        "motion_checked": sum(r[8] is not None for r in records),
        "inherited": inherited,
        "improved": better,
        "regressed": worse,
        "unchanged": count - inherited - better - worse,
        "before": metrics(total[:9]),
        "after": metrics(total[9:]),
        "counts": dict(zip(fields[4:], total, strict=True)),
    }
    stats["contacts"] = (root / "pair.log").is_file()
    (root / "summary.json").write_text(json.dumps(stats, indent=2))
    (root / "characters.json").write_text(json.dumps(banks, indent=2))
    with (root / "pixel-clips.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["bank", "action", "frames", "worst_direction", "worst_frame", "worst_loss"]
            + [s + k for s in ("prior_", "current_") for k in stats["before"]]
            + [
                "motion",
                "reason",
                "regression_direction",
                "regression_frame",
                "loss_increase_pp",
            ]
        )
        for r in records:
            status = "" if r[8] is None else "previous" if r[8] else "refitted"
            writer.writerow([*r[:6], *r[6].values(), *r[7].values(), status, *r[8:]])
    template = Path(__file__).with_suffix(".html").read_text()
    data = json.dumps([stats, banks, records], separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    (root / "index.html").write_text(template.replace("/*DATA*/", data))
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    index(args.prior, args.root)
    print(json.dumps(summarize(args.root), indent=2))

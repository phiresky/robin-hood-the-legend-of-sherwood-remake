"""Measure every directional sprite separately at its native game anchor."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from fidelity import load, overlap
from roster import source


def features(path):
    mask = load(path)[1]
    y, x = np.nonzero(mask)
    if not len(x):
        return mask, 0, np.zeros(8)
    # The extent in each direction reacts to thin projecting props that
    # occupy too little of the silhouette to move the overlap score much.
    return (
        mask,
        len(x),
        np.array(
            [
                x.min(),
                x.max(),
                y.min(),
                y.max(),
                (x + y).min(),
                (x + y).max(),
                (x - y).min(),
                (x - y).max(),
            ]
        ),
    )


def compare(old, new, dx, dy):
    a, na, u = old
    b, nb, v = new
    common = overlap(a, b, dx, dy)
    union = na + nb - common
    delta = v - u + [dx, dx, dy, dy, dx + dy, dx + dy, dx - dy, dx - dy]
    delta = np.abs(delta).astype(float)
    delta[4:] /= np.sqrt(2)
    return (common / union if union else 1.0, delta.mean(), delta.max(), na, nb)


def rows(bank, baked, viewer, selected=None):
    original = source(bank)
    a, b = [
        json.loads((root / "manifest.json").read_bytes())["profiles"][0]
        for root in (original, baked)
    ]
    cache = {}
    for ref, row in zip(a["rows"], b["rows"], strict=True):
        if any(
            ref[k] != row[k]
            for k in ("action", "direction", "action_id", "action_done")
        ):
            raise ValueError(f"{bank}: row mismatch")
        action, d = row["action"], row["direction"]
        if selected is not None and action not in selected:
            continue
        for i, (f, g) in enumerate(zip(ref["frames"], row["frames"], strict=True)):
            if any(f[k] != g[k] for k in ("delay", "distance", "sound_id")):
                raise ValueError(f"{bank}: metadata mismatch")
            x, y = [f["offset_" + t] - a["center_" + t] for t in "xy"]
            dx, dy = [
                round(g["offset_" + t] - b["center_" + t] - off)
                for t, off in zip("xy", (x, y))
            ]
            path = original / ref["path"] / f["file"]
            if viewer and d < 16:
                path = (viewer / "assets", bank, ref["action_id"], d, i, x, y)
            file = baked / row["path"] / g["file"]
            if file not in cache:
                cache[file] = features(file)
            score, extent, worst, na, nb = compare(features(path), cache[file], dx, dy)
            yield (
                action,
                d,
                i,
                f["delay"] + 1,
                round(score, 6),
                round(extent, 4),
                round(worst, 4),
                na,
                nb,
            )


HEADER = (
    "action",
    "direction",
    "frame",
    "ticks",
    "iou",
    "extent_px",
    "max_extent_px",
    "source_area",
    "render_area",
)


def measure(bank, baked, viewer, dest, selected=None, previous=None):
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    with tmp.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(HEADER)
        if previous:
            with previous.open() as old:
                reader = csv.reader(old)
                if tuple(next(reader)) != HEADER:
                    raise ValueError("Invalid previous audit")
                writer.writerows(r for r in reader if r[0] not in selected)
        writer.writerows(rows(bank, baked, viewer, selected))
    tmp.replace(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--sprites", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--viewer", type=Path)
    args = parser.parse_args()
    for bank in args.banks:
        measure(
            bank,
            args.sprites / f"Cast {bank}.rhs.d",
            args.viewer,
            args.out / (bank + ".csv"),
        )

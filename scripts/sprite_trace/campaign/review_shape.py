"""Compare a revised character mesh on the complete animation set."""

import argparse
import csv
import json
import shutil
from pathlib import Path

import numpy as np

import frame_audit
from review_cast import bake_edits


def summary(path):
    with path.open() as f:
        rows = list(csv.DictReader(f))
    return np.mean(
        [[float(r[k]) for k in ("iou", "extent_px", "max_extent_px")] for r in rows],
        axis=0,
    )


def assess(bank, prior, root, shapes):
    folder = f"Cast {bank}.rhs.d"
    base = prior / "patch" / folder
    rendered = root / "patch" / folder
    model = bank + ".glb"
    original = prior / "models" / model
    candidate = shapes / model
    for name in ("after", "models"):
        (root / name).mkdir(parents=True, exist_ok=True)
    before = prior / "after" / (bank + ".csv")
    after = root / "after" / before.name
    keep = False
    if candidate.is_file() and candidate.read_bytes() != original.read_bytes():
        actions = dict.fromkeys(
            r["action"]
            for r in json.loads((base / "manifest.json").read_bytes())["profiles"][0][
                "rows"
            ]
        )
        bake_edits(bank, base, candidate, rendered, actions, "mesh")
        trial = root / "proposed" / before.name
        frame_audit.measure(bank, rendered, Path("CastViewer"), trial)
        i, e, m = summary(before)
        j, f, n = summary(trial)
        keep = j > i and j - i + 0.008 * (e - f) + 0.003 * (m - n) > 0
        print(
            bank, round(i, 5), round(j, 5), round(m, 3), round(n, 3), keep, flush=True
        )
    if not keep:
        rendered.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / "manifest.json", rendered / "manifest.json")
        # No model changes. Keep the prior measurements and renders together.
    shutil.copyfile(trial if keep else before, after)
    shutil.copyfile(candidate if keep else original, root / "models" / model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    for item in ("prior", "root", "shapes"):
        parser.add_argument("--" + item, type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        assess(bank, args.prior, args.root, args.shapes)

"""Refine accepted campaign tracks and score them against the same source views."""

import argparse
import csv
import importlib
import os
import shutil
from pathlib import Path

import numpy as np

import contact_fit
from repair_cast import family, refit
from review_cast import review


def refine(bank, prior, root, models, threshold=0.50):
    folder = f"Cast {bank}.rhs.d"
    for name in ("before", "candidate", "base", "patch"):
        (root / name).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(
        prior / "after" / (bank + ".csv"), root / "before" / (bank + ".csv")
    )
    for name in ("base", "patch"):
        dst = root / name / folder
        dst.mkdir(exist_ok=True)
        shutil.copyfile(
            prior / "patch" / folder / "manifest.json", dst / "manifest.json"
        )
    with (prior / "inventory.csv").open() as stream:
        weak = {
            r["action"]
            for r in csv.DictReader(stream)
            if r["bank"] == bank
            and float(r["final_fit"]) < threshold
            and int(r["directions"]) == 16
        }
    specialist = importlib.import_module("refine_" + family(bank)).repair

    def hook(bank, clip, actor, tracks, original):
        if clip.name == "WaitingHidden":
            return
        specialist(bank, clip.name, actor, tracks)
        if (
            clip.name in weak
            and ("Hips", "translation") in tracks
            and all(
                k in original and np.array_equal(v, original[k])
                for k, v in tracks.items()
            )
        ):
            contact_fit.fit(bank, clip, actor, tracks)

    refit(models / (bank + ".glb"), root / "candidate" / (bank + ".glb"), hook=hook)
    review(bank, models, root, prefix="refined")
    # Keep prior renders available when only a subset of the clips changed.
    dest = root / "patch" / folder / "frames"
    dest.mkdir(exist_ok=True)
    for src in (prior / "patch" / folder / "frames").glob("fit-*.png"):
        if not (dest / src.name).exists():
            os.link(src, dest / src.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--threshold", type=float, default=0.50)
    args = parser.parse_args()
    for bank in args.banks:
        refine(bank, args.prior, args.root, args.models, args.threshold)

"""Refine hard-to-read poses after the body shape check, keeping clips intact."""

import argparse
import csv
import json
import os
import shutil
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation

import polish_ranged
import polish_robin
import polish_special
import polish_staff
import polish_target
from refine_civilians import JOINTS, _contour
from repair_cast import refit
from review_cast import review


def contours(bank, clip, actor, tracks):
    # Keep handheld props and planted locomotion on their dedicated fits.
    if any(key[1] == "scale" and v.any() for key, v in tracks.items()):
        return
    if not all((j, "rotation") in tracks for j in JOINTS):
        return
    n = len(clip.extras["frames"])
    keys = [("Hips", "translation")] + [(j, "rotation") for j in JOINTS]
    poses = []
    for k in range(n):
        seed = {key: v[k].copy() for key, v in tracks.items()}
        poses.append(_contour(actor, bank, seed, clip.extras["actionId"], k))
    mode = "wrap" if clip.extras["loop"] else "nearest"
    for key in keys:
        src = tracks[key][:n]
        dst = np.array([p[key] for p in poses])
        if key[1] == "translation":
            src += gaussian_filter1d(dst - src, 0.50, axis=0, mode=mode)
        else:
            rot = Rotation.from_quat(src)
            delta = (Rotation.from_quat(dst) * rot.inv()).as_rotvec()
            src[:] = (
                Rotation.from_rotvec(gaussian_filter1d(delta, 0.50, axis=0, mode=mode))
                * rot
            ).as_quat()


def polish(bank, prior, geometry, root):
    folder = f"Cast {bank}.rhs.d"
    for name in ("before", "base", "patch", "candidate"):
        (root / name).mkdir(parents=True, exist_ok=True)
    table = geometry / "after" / (bank + ".csv")
    shutil.copyfile(table, root / "before" / table.name)
    for name in ("base", "patch"):
        dest = root / name / folder
        dest.mkdir(exist_ok=True)
        shutil.copyfile(
            geometry / "patch" / folder / "manifest.json", dest / "manifest.json"
        )
    scores = defaultdict(list)
    with table.open() as f:
        for row in csv.DictReader(f):
            scores[row["action"]].append(float(row["iou"]))

    def hook(bank, clip, actor, tracks, original):
        action = clip.name
        if (
            bank.startswith("Knight")
            or bank == "Mendicant"
            or action == "WaitingHidden"
        ):
            return
        for module in (
            polish_ranged,
            polish_robin,
            polish_special,
            polish_staff,
            polish_target,
        ):
            module.repair(bank, action, actor, tracks)
        if ("Hips", "translation") not in tracks or len(scores[action]) != 16 * len(
            clip.extras["frames"]
        ):
            return
        if (
            action.startswith(("Walking", "Running", "Strafing"))
            or "Cape" in action
            or "Anonymous" in action
        ):
            return
        if np.mean(scores[action]) < 0.54 and all(
            k in original and np.array_equal(v, original[k]) for k, v in tracks.items()
        ):
            contours(bank, clip, actor, tracks)

    src = geometry / "models" / (bank + ".glb")
    refit(src, root / "candidate" / src.name, hook=hook)
    review(bank, geometry / "models", root, prefix="polished")
    # Keep all sparse layers available alongside the final manifest.
    rendered = root / "patch" / folder
    images = rendered / "frames"
    images.mkdir(exist_ok=True)
    rows = json.loads((rendered / "manifest.json").read_bytes())["profiles"][0]["rows"]
    for file in {f["file"] for row in rows for f in row["frames"]}:
        if (
            file.startswith(("fit-", "refined-", "mesh-"))
            and not (images / file).exists()
        ):
            base = geometry if file.startswith("mesh-") else prior
            os.link(base / "patch" / folder / "frames" / file, images / file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("banks", nargs="+")
    for item in ("prior", "geometry", "root"):
        parser.add_argument("--" + item, type=Path, required=True)
    args = parser.parse_args()
    for bank in args.banks:
        polish(bank, args.prior, args.geometry, args.root)

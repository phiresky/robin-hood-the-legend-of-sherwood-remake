"""Plant the support glove during the two crossbow stand-up animations."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from batches import height, reference_height
from crossbow_recovery import _world
from repair_cast import refit
from stock_playback import correct

# Triangulated from the front, back and both side views in sprite pixels.
PLANT = (14, 1.3, 2.4)
PATH = (PLANT, PLANT, PLANT, (13.5, 7.8, 3.8), (10, 18.3, 15.5))
LENGTHS = {"StandingUp": 7, "StandingUpBow": 9}


def rise(bank, clip, a, tr, original):
    if len(clip.extras["frames"]) != LENGTHS[clip.name]:
        raise ValueError(f"Unexpected stand-up timing for {clip.name}")
    size = reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    px = height(bank) / size
    bind = a.transforms()
    h, f, g = [a.names["Left" + s] for s in ("Hand", "ForeArm", "Grasp")]
    for i, target in enumerate(PATH):
        w = _world(a, tr, i)
        if i < 4:
            # Extend the wrist towards the ground while pushing up. At
            # key four retain its original orientation for the next grip.
            aim = align(
                unit(w[g, :3, 3] - w[h, :3, 3]),
                unit(np.array(target) / px - w[f, :3, 3]),
            )
            tr["LeftHand", "rotation"][i] = Rotation.from_matrix(
                w[f, :3, :3].T @ aim @ w[h, :3, :3]
            ).as_quat()
            w = _world(a, tr, i)
        delta = np.array(target) - w[g, :3, 3] * px
        correct(a, tr, i, px, bind, size, w, "Left", delta)
        actual = _world(a, tr, i)[g, :3, 3] * px
        if np.linalg.norm(actual - target) > 1:
            raise ValueError(f"Unreachable palm target at {clip.name} key {i}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    dst = args.out / args.src.name
    if dst.resolve() == args.src.resolve() or args.src.stem != "Crossbowman00":
        p.error("Use a native Crossbowman00 bank and a separate output directory")
    args.out.mkdir(exist_ok=True, parents=True)
    refit(args.src, dst, only=set(LENGTHS), hook=rise)

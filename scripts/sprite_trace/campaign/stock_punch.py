"""Fit the carried crossbow to the left hand during a right-handed punch."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from crossbow_recovery import _world
from reconstruct_bow import _crossbow
from repair_cast import refit
from stock_fall import pose
from stock_playback import correct

# Center, stirrup direction and limb axis traced across 16 views. The
# third and fourth keys have identical equipment silhouettes. Keep the
# initial two-handed pose intact for the transition into the strike.
IMPACT = (
    (11.827754, 19.006456, -6.407453),
    (0.379223, 0.699024, 0.606263),
    (0.843294, -0.530769, 0.084492),
)
PATH = (
    (
        (-6.405529, 26.077162, 10.638935),
        (-0.579845, 0.813773, 0.039412),
        (0.735423, 0.54361, -0.404526),
    ),
    (
        (-5.69659, 23.414325, 11.073892),
        (-0.606634, 0.793439, 0.049503),
        (0.537323, 0.455116, -0.710037),
    ),
    IMPACT,
    IMPACT,
    (
        (12.317248, 20.132363, 6.230916),
        (0.188933, 0.860691, 0.472774),
        (0.449491, -0.503846, 0.737629),
    ),
    (
        (3.932034, 23.301249, 11.785552),
        (0.291599, 0.858899, 0.421026),
        (-0.416408, -0.282277, 0.864248),
    ),
    (
        (-0.688135, 26.649916, 12.848228),
        (0.457113, 0.696084, 0.553638),
        (-0.767726, -0.005472, 0.640755),
    ),
)


def punch(bank, clip, a, tr, original):
    n = len(clip.extras["frames"])
    if n != len(PATH) + 1:
        raise ValueError("Unexpected punch timing")
    size = reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
    px = height(bank) / size
    bind = a.transforms()
    hand = a.names["LeftGrasp"]
    for i in range(1, n):
        center, rot = pose(i - 1, PATH)
        offset = rot[:, 2] * 6.4
        w = _world(a, tr, i)
        delta = center + offset - w[hand, :3, 3] * px
        correct(a, tr, i, px, bind, size, w, "Left", delta)
        actual = _world(a, tr, i)[hand, :3, 3]
        tr["Crossbow", "translation"][i] = actual - offset / px
        tr["Crossbow", "rotation"][i] = Rotation.from_matrix(rot).as_quat()
    _crossbow(clip.name, tr, n)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    dst = args.out / args.src.name
    if dst.resolve() == args.src.resolve() or args.src.stem != "Crossbowman00":
        p.error("Use a native Crossbowman00 bank and a separate output directory")
    args.out.mkdir(exist_ok=True, parents=True)
    refit(args.src, dst, only={"Hitting"}, hook=punch)

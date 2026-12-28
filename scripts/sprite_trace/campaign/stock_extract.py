"""Share the traced arrow pull across matching crossbow sequences."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from armfit import align, unit
from batches import height, reference_height
from carryfit import subset
from crossbow_recovery import _world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from stock_playback import axes, correct

SOURCE = "ExtractingArrowBow"
LENGTHS = {SOURCE: 12, "ExtractingArrowSword": 12, "ExtractingArrowUpright": 10}


def extract(a, tr, px):
    # The arrow rotates around its embedded tip before the left glove
    # pulls it clear. Keep the existing free-flight key after release.
    for k in (5, 6, 7):
        w = _world(a, tr, k)
        hand = w[a.names["LeftGrasp"], :3, 3] * px
        tip = tr["ExtractionArrow", "translation"][k] * px
        if k == 5:
            axis = unit(tip - hand)
        else:
            q = Rotation.from_quat(tr["ExtractionArrow", "rotation"][k])
            axis = q.as_matrix()[:, 1]
            tip = hand + axis * 6
        tr["ExtractionArrow", "rotation"][k] = Rotation.from_matrix(
            align([0, 1, 0], axis)
        ).as_quat()
        tr["ExtractionArrow", "translation"][k] = tip / px


def regrip(a, tr, size, px):
    bind = a.transforms()
    for i in (10, 11):
        w = _world(a, tr, i)
        direction = axes(tr, i)[:, 2]
        # Bring the stock inside both arms' reach for the final turn.
        shift = np.array([1.5, 0, -1.4])
        origin = tr["Crossbow", "translation"][i] * px + shift
        tr["Crossbow", "translation"][i] += shift / px
        for side, offset in (("Right", -3.5), ("Left", 4.0)):
            hand = w[a.names[side + "Grasp"], :3, 3] * px
            delta = origin + offset * direction - hand
            correct(a, tr, i, px, bind, size, w, side, delta)


def run(src, out):
    dst = out / src.name
    if dst.resolve() == src.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    out.mkdir(exist_ok=True, parents=True)
    actor, _ = subset(src, tuple(LENGTHS))
    donor = next(c for c in actor.a.animations if c.name == SOURCE)
    ref = tracks_for(actor, donor)

    def apply(bank, clip, a, tr, original):
        n = len(clip.extras["frames"])
        if n != LENGTHS[clip.name] or tr.keys() != ref.keys():
            raise ValueError(f"Unexpected extraction tracks in {clip.name}")
        # The first ten original poses match in all sixteen headings.
        # Sword and Bow also share their two extra recovery poses.
        for key, values in tr.items():
            values[:n] = ref[key][:n]
        size = reference_height(a.a.asset.extras, np.ptp(a.v[:, 1]))
        px = height(bank) / size
        extract(a, tr, px)
        if n == 12:
            regrip(a, tr, size, px)
        tr["Crossbow", "scale"][:n] = 0.95
        _crossbow(clip.name, tr, n)

    refit(src, dst, only=set(LENGTHS), hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out)

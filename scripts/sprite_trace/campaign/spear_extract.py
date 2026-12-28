"""Align the spearman's arrow pull, retaining the final fighting pose."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from armfit import align, unit
from guard_bank import solve
from guard_pickup import relax
from halberd import prop_scale
from motion_arrow import repair
from precision_feet import world
from repair_cast import refit
from spatial_splat import Renderer
from stock_swing import grip

ACTION = "ExtractingArrowSword"


def adjust(a, tr, px):
    tip = tr["ExtractionArrow", "translation"]
    q = tr["ExtractionArrow", "rotation"]
    # At first contact the tip stays in the wound. It moves with the
    # palm through the next two keys, then drops in front of the boots.
    for i in (3, 4, 5):
        m = world(a, tr, i)
        hand = m[a.names["LeftGrasp"], :3, 3] * px
        if i == 3:
            point = tip[i] * px
            D = unit(point - hand)
        else:
            D = R.from_quat(q[i]).as_matrix()[:, 1]
            point = hand + D * 8
        q[i] = R.from_matrix(align([0, 1, 0], D)).as_quat()
        tip[i] = point / px
    tip[6] = [v / px for v in [4, 17, 14]]
    q[6] = R.from_matrix(align([0, 1, 0], unit(np.array([-6, 14, -7])))).as_quat()
    tip[7] = tip[6]
    q[7] = q[6]


def step(bank, c, a, tr, orig, gpu):
    if len(c.extras["frames"]) != 8 or c.extras["loop"]:
        raise ValueError(c.name)
    px = prop_scale(a, bank)
    target = [
        [8, 27, 14],
        [6, 26, 14],
        [2, 30, 15],
        [-9, 37, 8],
        [-11, 36, 12],
        [12, 37, 17],
        [8, 28, 16],
    ]
    offsets = [-8, -7, -7, -7, -7, -7, -7]
    for (name, k), v in tr.items():
        if k == "rotation" and any(
            name.endswith(s) for s in ("Arm", "Hand", "Shoulder")
        ):
            v[:7] = v[7]
    for rep in range(4):
        if rep:
            solve(gpu, bank, c, a, tr, 18)
        for (name, k), v in tr.items():
            if k != "rotation" or name in ("Pole", "ExtractionArrow") or "Curl" in name:
                continue
            relax(v, count=8, threshold=30)
        for i in range(7):
            for kind in ["rotation", "translation"]:
                tr["Pole", kind][i] = orig["Pole", kind][i]
            p = tr["Pole", "translation"][i] * px
            D = R.from_quat(tr["Pole", "rotation"][i]).as_matrix()[:, 1]
            goal = np.array([p + offsets[i] * D, target[i]])
            grip(a, tr, i, px, palms=goal, weapon="Pole")
        for key in tr:
            tr[key][7] = orig[key][7]
    repair(bank, c, a, tr, orig)
    adjust(a, tr, px)


def run(src, dst):
    if src.stem != "Guard B00":
        raise ValueError(src)
    gpu = Renderer()
    try:
        refit(
            src, dst, only={ACTION}, hook=lambda *args: step(*args, gpu), isolated=True
        )
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)

"""Fit a one-handed reach for ale while the other hand supports the polearm."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation as R

from guard_bank import solve
from halberd import prop_scale
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_swing import grip


def relax(v, count=10, threshold=38):
    """Spread large turns over adjacent keys before restoring both grips."""
    r = R.from_quat(v[:count])
    d = (r[:-1].inv() * r[1:]).as_rotvec()
    f = np.maximum(
        0, 1 - np.radians(threshold) / np.maximum(np.linalg.norm(d, axis=1), 0.01)
    )
    turn = d * f[:, None] * 0.32
    v[:count] = (
        r * R.from_rotvec(np.vstack([turn, [0, 0, 0]]) - np.vstack([[0, 0, 0], turn]))
    ).as_quat()


def step(bank, c, a, tr, orig, gpu):
    if len(c.extras["frames"]) != 10 or c.extras["actionDone"] != 3 or c.extras["loop"]:
        raise ValueError("Unexpected pickup timing")
    spear = bank == "Guard B00"
    # Free palm in native pixels and distance of the other palm along the shaft.
    px = prop_scale(a, bank)
    target = [
        [-7, 26, 17],
        [-3, 18, 21],
        [1, 5, 21],
        [-3, 6, 20],
        [0, 18, 19],
        [1, 24, 16],
        [1, 32, 14],
        [0, 39, 11],
        [0, 46, 7],
        [1, 32, 14],
    ]
    offset = [-8, -8, -8, -8, 6, 5, 7, 8, 8, 7]
    if spear:
        offset = [11, 2, 0, 0, 6, 6, 6, 6, 6, 6]
        target[0] = [-10, 26, -1]
        target[1] = [-10, 19, 16]
        target[6:] = [[-1, 35, 13], [-1, 43, 9], [-1, 48, 6], [-2, 35, 12]]
    # Searching shares the reach. Seed the torso and legs from that clip,
    # then solve the arm on the appropriate side for each guard.
    donor = tracks_for(a, next(x for x in a.a.animations if x.name == "Searching"))
    for key in tr:
        if key in donor and "Curl" not in key[0]:
            tr[key][:4] = donor[key][:4]
    for rep in range(4):
        if rep:
            solve(gpu, bank, c, a, tr, 10)
        for (name, kind), v in tr.items():
            if kind != "rotation" or name == "Pole" or "Curl" in name:
                continue
            relax(v)
        for i in range(10):
            for kind in ["translation", "rotation"]:
                tr["Pole", kind][i] = orig["Pole", kind][i]
            p = tr["Pole", "translation"][i] * px
            D = R.from_quat(tr["Pole", "rotation"][i]).as_matrix()[:, 1]
            goal = np.array([p + offset[i] * D, target[i]])
            if spear:
                goal = goal[::-1]
            grip(a, tr, i, px, palms=goal, weapon="Pole")
    if not spear:
        for v in tr.values():
            v[9] = v[6]


def run(src, dst):
    if src.stem not in ("Guard A00", "Guard B00"):
        raise ValueError(src)
    gpu = Renderer()
    try:
        refit(
            src,
            dst,
            only={"DrinkingAle"},
            hook=lambda *args: step(*args, gpu),
            isolated=True,
            references=("Searching",),
        )
    finally:
        gpu.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)

"""Recover the one-handed pickup and alerted glance from sixteen sprite views."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_fall import pose
from stock_swing import grip

# Crossbow center in native pixels, direction toward the stirrup, limb axis.
# The numbered poses share identical silhouettes and colors at every heading.
STOCK = [
    [[-9.721, 28.7, 7.838], [0.146, -0.067, 0.987], [0.989, 0.046, -0.143]],
    [[4.343, 13.865, 12.427], [0.372, 0.57, 0.733], [0.256, 0.695, -0.671]],
    [[11.568, 18.153, -2.588], [0.559, -0.363, 0.745], [-0.439, 0.633, 0.638]],
    [[11.568, 18.087, -2.495], [0.552, -0.369, 0.748], [-0.454, 0.619, 0.641]],
    [[10.351, 20.105, -5.82], [0.526, -0.346, 0.777], [-0.366, 0.732, 0.574]],
    [[13.099, 19.223, -4.598], [0.204, 0.09, 0.975], [-0.536, 0.843, 0.035]],
    [[14.5, 18.793, -4], [-0.059, 0.265, 0.962], [-0.563, 0.787, -0.251]],
    [[14.251, 18.772, -1.708], [-0.027, 0.407, 0.913], [-0.542, 0.761, -0.355]],
    [[13.912, 19.393, 0.363], [-0.008, 0.57, 0.822], [-0.512, 0.704, -0.493]],
    [[13.533, 19.927, 2.884], [0.008, 0.688, 0.726], [-0.494, 0.634, -0.596]],
    [[11.503, 17.687, 0.986], [0.367, -0.046, 0.929], [-0.437, 0.873, 0.216]],
    [[-8.795, 28.757, 7.31], [0.104, -0.084, 0.991], [0.994, 0.035, -0.101]],
    [[-9.516, 28.822, 7.048], [0.035, -0.15, 0.988], [0.999, 0.011, -0.033]],
    [[-9.62, 28.247, 6.518], [-0.029, -0.145, 0.989], [0.999, -0.038, 0.023]],
]
KEYS = {
    "LookingRightAlerted": [11, 12, 13, 12, 11],
    "DrinkingAle": range(10),
    "Searching": [0, 1, 2, 3, 2, 10, 0],
    "WakingUp": [0, 1, 3, 2, 3, 2, 10, 0],
}
RIGHT_HAND = [
    None,
    [-7, 12, 15],
    [0, 3, 22],
    [-2, 4, 22],
    [0, 12, 16],
    [1, 18, 14],
    [0, 28, 12],
    [0, 37, 8.5],
    [1, 43, 6.1],
    [-1, 34, 11],
    [2, 13, 16],
]
SUPPORT = [0, 5, 3, 3, 3, 3, 3, 3, 3, 3, 3]


def step(bank, c, a, tr, orig, gpu):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    if n != len(KEYS[c.name]):
        raise ValueError(c.name)
    for i, k in enumerate(KEYS[c.name]):
        p, r = pose(k, STOCK)
        tr["Crossbow", "translation"][i] = p / px
        tr["Crossbow", "rotation"][i] = R.from_matrix(r).as_quat()
    for rep in range(4):
        if rep:
            solve(gpu, bank, c, a, tr, 13)
        for i, k in enumerate(KEYS[c.name]):
            if k == 0 or k >= 11:
                grip(a, tr, i, px, (-3.5, 4.0), (0.01, 0.3))
                continue
            p, r = pose(k, STOCK)
            tr["Crossbow", "translation"][i] = p / px
            tr["Crossbow", "rotation"][i] = R.from_matrix(r).as_quat()
            goal = np.array([RIGHT_HAND[k], p + r[:, 2] * SUPPORT[k]])
            grip(a, tr, i, px, palms=goal)

    _crossbow(c.name, tr, n)


def run(src, dst):
    if not src.stem.startswith("Crossbowman"):
        raise ValueError(src)
    # Fit one donor for each distinct pose. The repeated wake-up reaches
    # keep their own frame durations and events.
    with TemporaryDirectory() as temp:
        path = Path(temp) / src.name
        gpu = Renderer()
        try:
            refit(
                src,
                path,
                only=set(KEYS) - {"WakingUp"},
                hook=lambda *args: step(*args, gpu),
            )
        finally:
            gpu.close()
        a, _ = subset(path, tuple(KEYS) + ("WaitingAlerted",))
        poses = {c.name: tracks_for(a, c) for c in a.a.animations}
    donors = (
        [("DrinkingAle", k) for k in range(10)]
        + [("Searching", 5)]
        + [("LookingRightAlerted", k) for k in range(3)]
    )
    # These endpoints are identical to the alerted idle sprites. Preserve
    # the same elbow bend when entering and leaving the shorter actions.
    donors[0] = ("WaitingAlerted", 3)
    donors[11] = ("WaitingAlerted", 0)

    def copy(bank, c, a, tr, orig):
        if len(c.extras["frames"]) != len(KEYS[c.name]):
            raise ValueError(c.name)
        for i, k in enumerate(KEYS[c.name]):
            name, j = donors[k]
            for key in tr:
                tr[key][i] = poses[name][key][j]

    refit(src, dst, only=set(KEYS), hook=copy)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    run(args.src, args.out / args.src.name)

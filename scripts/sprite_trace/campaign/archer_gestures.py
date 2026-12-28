"""Trace the archer's recoil, arrow removal and ale pickup in native pixels."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from archer_draw import palm
from guard_bank import solve
from halberd import prop_scale
from pixel_guard import rejected
from reconstruct_bow import _axes, _put
from repair_cast import refit
from spatial_splat import Renderer
from stock_swing import grip

# Grip position, bow front and limb axis from opposing views. A symmetric
# bow can fit with either end up, so track the same end through the turn.
BOW = [
    [[14.86, 26.891, -2.4], [0.789, -0.248, 0.562], [-0.493, 0.29, 0.82]],
    [[9.231, 23.993, -18.222], [0.859, -0.244, -0.45], [-0.435, 0.117, -0.893]],
    [[2.366, 22.223, -21.119], [0.605, -0.325, -0.727], [-0.605, 0.407, -0.685]],
    [[9.214, 23.974, -18.228], [0.857, -0.249, -0.451], [-0.436, 0.117, -0.892]],
    [[14.911, 26.946, -2.4], [0.793, -0.24, 0.56], [-0.493, 0.288, 0.821]],
    [[14.754, 23.4, -5.497], [0.839, -0.542, -0.042], [0.191, 0.367, -0.91]],
    [[11.314, 20.988, 0.916], [0.609, -0.793, 0.023], [0.25, 0.164, -0.954]],
    [[11.21, 22.437, 5.585], [0.574, -0.751, 0.326], [0.415, -0.077, -0.907]],
    [[9.687, 24.829, 8.365], [0.423, -0.687, 0.591], [0.554, -0.319, -0.769]],
    [[8.589, 27.373, 9.6], [0.708, 0.399, 0.582], [-0.703, 0.471, 0.532]],
    [[10.4, 27.903, 8.6], [0.869, 0.448, 0.209], [-0.484, 0.685, 0.544]],
]
# Shaft origin and direction. The two recoil poses repeat in reverse.
ARROW = [
    [[2.742, 40.381, -5.279], [-0.577, -0.54, -0.613]],
    [[-1.532, 43.02, -1.755], [-0.966, 0.026, 0.255]],
    [[-1.16, 42.988, -0.905], [-0.947, 0.024, 0.319]],
    [[3.184, 40.904, 3.9], [-0.545, 0.415, -0.729]],
    [[5.509, 38.357, 8.15], [-0.07, 0.194, -0.979]],
    [[1.695, 45.722, 14.974], [0.814, 0.389, -0.432]],
    [[-3.5, 29.0, 14.0], [0.40, 0.64, -0.66]],
]
PULL = [
    [-1, 34, 12],
    [6, 32, 9],
    [3, 30, 10],
    [6, 32, 9],
    [-1, 34, 12],
    [7, 38, 9],
    [6, 37, 15],
    [-4, 43, 18],
    [-4, 32, 16],
    [-6, 32, 9],
    [-1, 36, 16],
]
# Glove locations triangulated from bright skin pixels in sixteen views.
DRINK = [
    [-9, 27, 1],
    [-10, 19, 15],
    [-2, 5, 19],
    [-3, 7, 23],
    [0, 19, 19],
    [0, 29, 15],
    [0, 37, 11],
    [2, 44, 10],
    [2, 51, 7],
    [-1, 40, 10],
]
# During the first four keys the left hand stays on the bow.
SUPPORT = [
    [8, 24, 6],
    [7, 23, 3],
    [6, 25, 3],
    [7, 25, 3],
    [7, 25, 4],
    [7, 27, 4],
]


def pull(gpu, b, c, a, tr, orig):
    px = prop_scale(a, b)
    n = len(c.extras["frames"])
    if n != (10 if c.name == "ExtractingArrowUpright" else 11):
        raise ValueError("Unexpected extraction timing")

    def setpose(i):
        p, z, y = np.array(BOW[i])
        if i in (1, 2, 3, 5, 6, 7, 8):
            y = -y
        rot = Rotation.from_matrix(np.stack([np.cross(y, z), y, z], axis=1))
        q = rot.as_quat()
        grip(
            a,
            tr,
            i,
            px,
            palms=np.array([PULL[i], p]),
            weapon="Bow",
            wrist_extension=0.05,
        )
        center = palm(a, tr, i, "Left")
        _put(tr, "Bow", i, center, q, 1)
        for node, sign in [("Upper string", 1), ("Lower string", -1)]:
            tip = center + rot.apply([0, sign * 0.356, -0.129]) * 1.78
            _put(
                tr,
                node,
                i,
                tip,
                _axes(-sign * y, rot.as_matrix()[:, 0]),
                [1.75, 0.356, 1.75],
            )
        if 5 <= i <= 7:
            # Seed the next body solve close to the original shaft direction.
            axis = Rotation.from_quat(
                orig["ExtractionArrow", "rotation"][i]
            ).as_matrix()[:, 1]
            tr["ExtractionArrow", "translation"][i] = (
                palm(a, tr, i, "Right") + 4 * axis / px
            )

    def align():
        for k in range(9):
            j = [0, 1, 2, 1, 0, 3, 4, 5, 6][k]
            pos, axis = np.array(ARROW[j])
            if 5 <= k <= 7:
                pos = palm(a, tr, k, "Right") * px + 7 * axis
            tr["ExtractionArrow", "translation"][k] = pos / px
            tr["ExtractionArrow", "rotation"][k] = _axes(
                axis, np.array([0.0, 0.0, 1.0])
            )

    align()
    for rep in range(3):
        if rep:
            solve(gpu, b, c, a, tr, 12, mobile=True)
        for i in range(n):
            setpose(i)
        # The upright version returns to the stowed idle one key earlier.
        if n == 10:
            for key in tr:
                tr[key][9] = orig[key][9]
                if key[0] in ("Bow", "Upper string", "Lower string"):
                    tr[key][8] = orig[key][8]
            grip(
                a,
                tr,
                8,
                px,
                palms=np.array([PULL[8], palm(a, orig, 8, "Left") * px]),
                weapon="Bow",
                wrist_extension=0.05,
            )
    align()
    for i, j in [(3, 1), (4, 0)]:
        for key in tr:
            tr[key][i] = tr[key][j]


def drink(gpu, b, c, a, tr, orig):
    px = prop_scale(a, b)
    if len(c.extras["frames"]) != 10 or c.extras["actionDone"] != 3:
        raise ValueError("Unexpected pickup timing")
    for rep in range(2):
        if rep:
            solve(gpu, b, c, a, tr, 10, upper_only=True)
        for k in tr:
            if k[0] in ("Bow", "Lower string", "Upper string"):
                tr[k] = orig[k].copy()
        for i, hand in enumerate(DRINK):
            other = palm(a, orig, i, "Left") * px if i < 4 else SUPPORT[i - 4]
            grip(
                a,
                tr,
                i,
                px,
                palms=np.array([hand, other]),
                weapon="Bow",
                wrist_extension=0.05,
            )


def run(src, dst, root):
    if (
        src.name != "Archer00.glb"
        or dst.name != src.name
        or src.resolve() == dst.resolve()
    ):
        raise ValueError("Use an Archer00 master and a separate output")
    dst.parent.mkdir(parents=True, exist_ok=True)
    actions = {
        "DrinkingAle": drink,
        "ExtractingArrowSword": pull,
        "ExtractingArrowUpright": pull,
    }
    gpu = Renderer()
    try:

        def apply(b, c, a, tr, orig):
            actions[c.name](gpu, b, c, a, tr, orig)

        refit(src, dst, only=set(actions), hook=apply)
    finally:
        gpu.close()
    sources = sorted((root / "models").glob("Archer0?.glb"))
    if len(sources) != 6:
        raise ValueError("Expected six archer uniforms")
    for p in sources:
        if bad := rejected(p.stem, p, dst):
            raise ValueError(p.stem, bad)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    run(args.src, args.dst, args.root)

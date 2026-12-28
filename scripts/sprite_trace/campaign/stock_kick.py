"""Restore the crossbow kick and close palm gaps after stock_landing."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from guard_bank import solve
from guard_parry import rotate_towards
from halberd import prop_scale
from precision_feet import place_boot, world
from reconstruct_bow import _crossbow
from repair_cast import refit
from spatial_splat import Renderer
from stock_ladder import LANDING
from stock_playback import axes, distance, grasp

STRONG = "StrikingStraightStrongSword"
THRUST = "StrikingStraightSword"
# Toe position and boot direction from dark pixels inside the 16-view
# silhouette. Only the strong thrust kicks. Keys 3 and 4 hold the extension.
KICK = (
    ((8, 0, 4), (2, -3, 3)),
    ((6, 2.4, -1), (2, -4, 2)),
    ((5, 11, 12), (0, 0.5, 4)),
    ((5, 22, 22), (0, 4, 1)),
    ((5, 22, 22), (0, 4, 1)),
    ((5, 15, 17), (0, 2, 4)),
    ((6, 7, 11), (0, -2, 4)),
)


def strike(bank, c, a, tr, orig, gpu):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    if n != {STRONG: len(KICK), THRUST: 6}[c.name]:
        raise ValueError(c.name)
    for i in range(n):
        pos, direction = KICK[i if c.name == STRONG else 0]
        place_boot(a, tr, i, "Right", [-6, 0, 2], px, [-1, -3, 3])
        place_boot(a, tr, i, "Left", pos, px, direction)
    solve(gpu, bank, c, a, tr, 24)
    for i in range(n):
        place_boot(a, tr, i, "Right", [-6, 0, 2.4], px, None)
        if c.name == THRUST:
            place_boot(a, tr, i, "Left", [8.6, 0, 4], px, None)
    _crossbow(c.name, tr, n)


def close_grip(action, i, side, gap):
    # The hands cross while the bolt is loaded. Preserve its separate
    # finger fit. The last ladder key anticipates the two-handed idle.
    if action == "TransitionLoadingBow":
        return False
    return 1 < gap <= 2 or (
        action == LANDING and i == 1 and side == "Left" and 2 < gap <= 2.2
    )


def tighten(bank, c, a, tr, orig, *, both_held=False):
    if ("Crossbow", "rotation") not in tr:
        return
    px = prop_scale(a, bank)
    for i in range(len(c.extras["frames"])):
        if not tr["Crossbow", "scale"][i].any():
            continue
        w = world(a, tr, i)
        gaps = distance(grasp(a, w, tr, i, px))
        R = axes(tr, i)
        for j, side in enumerate(("Right", "Left")):
            needed = (
                gaps[j] > 0.85 if both_held else close_grip(c.name, i, side, gaps[j])
            )
            if not needed:
                continue
            for joint, parent, amount in [
                ("ForeArm", "Arm", 0.65),
                ("Hand", "ForeArm", 0.6),
                ("Arm", "Shoulder", 0.38),
                ("ForeArm", "Arm", 0.65),
            ]:
                w = world(a, tr, i)
                v = grasp(a, w, tr, i, px)[j]
                palm = w[a.names[side + "Grasp"], :3, 3]
                target = (
                    palm - R @ np.array([*v[:2], v[2] - np.clip(v[2], -6.8, 6.8)]) / px
                )
                rotate_towards(
                    a, tr, i, w, side + joint, side + parent, palm, target, amount
                )


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(
                src, first, only={STRONG, THRUST}, hook=lambda *args: strike(*args, gpu)
            )
        finally:
            gpu.close()
        refit(first, dst, hook=tighten)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

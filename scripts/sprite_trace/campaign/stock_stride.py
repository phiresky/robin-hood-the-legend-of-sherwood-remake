"""Recover the crossbow charge and both stair cycles after stock_stance."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import place_boot, world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_kick import tighten

CHARGE = "TransitionCharging"
STAIRS = "WalkingStairs"
ACTIONS = {CHARGE, STAIRS, STAIRS + "Alerted"}
# Toe seeds from the dark boot volumes across sixteen directions.
SWING = [
    (1, -7),
    (1, -4),
    (1, -1),
    (1, 2),
    (1, 5),
    (1, 7),
    (0, 8),
    (0, 6),
    (0, 4),
    (0, 2),
    (0, 0),
    (0, -2),
]
TOES = [
    ((-4, 10, -8), (4, 1, -10)),
    ((-4, 6, 3), (4, 2, -9)),
    ((-4, 4, 8), (4, 2, -7)),
    ((-4, 3, 13), (4, 3, -4)),
    ((-4, 3, 13), (4, 3, -4)),
    ((-5, 0, 11), (5, 1, -2)),
    ((-5, 0, 11), (5, 1, -2)),
    ((-5, 0, 7), (7, 0, 0)),
    ((-5, 0, 4), (7, 0, 1)),
    ((-5, 0, 4), (7, 0, 1)),
]


def support(k, j, point, advance):
    """The opposite boot follows six keys later. Keep the push-off free."""
    x, y, z = point
    if k < 6 or k == 11:
        return [x, max(y, 2.52), z]
    return [(2 * j - 1) * 3.65, np.clip(y, 0.2, 1.25), 3.8 + (8 - k) * advance]


def step(bank, c, a, tr, orig, gpu, regular):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    if c.name == CHARGE:
        if n != len(TOES):
            raise ValueError(c.name)
    elif (
        n != len(SWING)
        or not c.extras["loop"]
        or any(f[1] != (3 if c.name == STAIRS else 4) for f in c.extras["frames"])
    ):
        raise ValueError(c.name)
    # Seed both cycles from the ordinary walk. The earlier alerted fit
    # advanced the wrong knee at the start of the loop.
    for key, track in tr.items():
        if key[0].endswith(("Leg", "Foot", "ToeBase")):
            if c.name != CHARGE:
                track[:n] = regular[key][:n]
            else:
                track[:5] = orig[key][1]
                track[5:] = orig[key][5]
    for i in range(n):
        for j, side in enumerate(("Right", "Left")):
            s = 2 * j - 1
            if c.name == CHARGE:
                aim = [s, -5, 2] if j and i < 8 or not j and i < 3 else [s, -2, 4]
                place_boot(a, tr, i, side, TOES[i][j], px, aim)
            else:
                k = (i + j * 6) % 12
                y, z = SWING[k]
                place_boot(
                    a,
                    tr,
                    i,
                    side,
                    [s * 3.6, y, z],
                    px,
                    [s, -5, 2] if k < 3 else [s, -2, 4],
                )
    solve(gpu, bank, c, a, tr, 24)
    if c.name != CHARGE:
        for iteration in range(3):
            if iteration:
                solve(gpu, bank, c, a, tr, 7)
            for i in range(n):
                for j, side in enumerate(("Right", "Left")):
                    k = (i + j * 6) % 12
                    point = world(a, tr, i)[a.names[side + "ToeBase"], :3, 3] * px
                    place_boot(
                        a,
                        tr,
                        i,
                        side,
                        support(k, j, point, c.extras["frames"][i][1]),
                        px,
                    )
    tighten(bank, c, a, tr, orig, both_held=True)
    if c.name == CHARGE:
        for i, z in [(5, 9), (7, 7), (8, 5)]:
            place_boot(a, tr, i, "Right", [-5, 0, z], px)
            place_boot(a, tr, i, "Left", [6, 2.7 if i == 5 else 1, 0], px)
        # Exact duplicate sprites hold for a second timed key.
        for track in tr.values():
            for i in (3, 5, 8):
                track[i + 1] = track[i]
    _crossbow(c.name, tr, n)


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    ref, _ = subset(src, (STAIRS,))
    regular = tracks_for(ref, next(c for c in ref.a.animations if c.name == STAIRS))
    gpu = Renderer()
    try:
        refit(src, dst, only=ACTIONS, hook=lambda *args: step(*args, gpu, regular))
    finally:
        gpu.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

"""Fit the first rung and the climbing loop together after stock_kick."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from batches import height
from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import place_boot, world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_kick import tighten
from stock_ladder import POSES
from stock_playback import correct

LOOPS = {
    "ClimbingLadderUp",
    "ClimbingLadderDown",
    "ClimbingLadderUpAlerted",
    "ClimbingLadderDownAlerted",
}
ACTIONS = LOOPS | {name for name, (n, _) in POSES.items() if n == 2}


def boots(bank, c, a, tr, orig, gpu):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    if n != (12 if c.name in LOOPS else 2):
        raise ValueError(c.name)
    if n == 2:
        i = int(c.name.startswith("TransitionWaiting"))
        place_boot(a, tr, i, "Right", [-5, 0, 2], px, [-1, -3, 3])
        place_boot(a, tr, i, "Left", [3, 4, 5], px, [0, -3, 3])
    else:
        for i in (0, 11):
            place_boot(a, tr, i, "Right", [-3, -2, 2], px, [0, -3, 3])
            place_boot(a, tr, i, "Left", [3, 4, 4], px, [0, -3, 3])
    solve(gpu, bank, c, a, tr, 25 if n == 2 else 20)
    tighten(bank, c, a, tr, orig)
    _crossbow(c.name, tr, n)


def join(bank, c, a, tr, orig, donors):
    # Keep the standing key and the original hand placements at the
    # upper landing. Blend the lower end towards the first moving key.
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    for key in tr:
        tr[key][:n] = donors[c.name][key][:n]
    if n == 2:
        i = int(c.name.startswith("TransitionWaiting"))
        for key in tr:
            tr[key][1 - i] = orig[key][1 - i]
        ref = world(a, donors["ClimbingLadderUp"], 0)
        targets = [(i, ref, 0.16)]
    else:
        k = 11 if c.name.startswith("ClimbingLadderUp") else 0
        targets = [(k, world(a, orig, k), 1.0), (11 - k, world(a, orig, 11 - k), 0.45)]
    for i, ref, amount in targets:
        for side in ("Left", "Right"):
            m = world(a, tr, i)
            h, r = a.names[side + "Hand"], a.names["Hips"]
            d = ((ref[h, :3, 3] - ref[r, :3, 3]) - (m[h, :3, 3] - m[r, :3, 3])) * px
            correct(
                a, tr, i, px, a.transforms(), height(bank) / px, m, side, d * amount
            )
            if side == "Right":
                tr["Crossbow", "translation"][i] += (
                    world(a, tr, i)[h, :3, 3] - m[h, :3, 3]
                )
    _crossbow(c.name, tr, n)


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(src, first, only=ACTIONS, hook=lambda *args: boots(*args, gpu))
        finally:
            gpu.close()
        actor, _ = subset(first, tuple(ACTIONS))
        donors = {c.name: tracks_for(actor, c) for c in actor.a.animations}
        refit(src, dst, only=ACTIONS, hook=lambda *args: join(*args, donors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

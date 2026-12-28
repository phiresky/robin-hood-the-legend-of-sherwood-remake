"""Restore two-handed contact during close combat after stock_swing."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import place_boot
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_kick import tighten
from stock_swing import grip

DOWN = "StrikingDownSword"
LOW = "StrikingLowRightSmalltalk"
PARRY = "ParryingRightSmalltalk"
STUN = "BeingStunnedSword"
ACTIONS = {
    DOWN,
    LOW,
    PARRY,
    STUN,
    "StrikingLeftSmalltalk",
    "StrikingLowLeftSmalltalk",
    "StrikingRightSmalltalk",
}
# These frames have the same silhouette and color in every direction.
SHARED = (
    (DOWN, 1),
    ("TransitionWaitingSwordMenacing", 1),
    ("Menacing", 0),
    ("Menacing", 0),
    ("TransitionMenacingWaitingSword", 1),
)


def step(bank, c, a, tr, orig, gpu):
    px = prop_scale(a, bank)
    n = len(c.extras["frames"])
    stunned = c.name == STUN
    if n != (4 if stunned else 6):
        raise ValueError(c.name)
    if c.name == PARRY:
        tighten(bank, c, a, tr, orig, both_held=True)
        for k in tr:
            tr[k][:1] = orig[k][:1]
            tr[k][2:] = orig[k][2:]
        return
    # Short strikes use a narrower hold than the full swings.
    passes, iterations = (3, 12) if stunned else (4, 8)
    for rep in range(passes + 1):
        for i in range(1, n):
            if stunned:
                grip(a, tr, i, px)
            else:
                grip(a, tr, i, px, (-6.75, 0.45), (0.018, 0.39))
        if rep != passes:
            solve(gpu, bank, c, a, tr, iterations)
        for i in range(1, n):
            place_boot(a, tr, i, "Right", [-6, 0, 2.4], px)
            place_boot(a, tr, i, "Left", [8.6, 0, 4], px)
    for k in tr:
        tr[k][0] = orig[k][0]
        if stunned:
            tr[k][3] = tr[k][1]
        else:
            tr[k][4] = tr[k][3]
    _crossbow(c.name, tr, n)


def share(bank, c, a, tr, orig, poses):
    if len(c.extras["frames"]) != 1 + len(SHARED):
        raise ValueError(c.name)
    for i, (name, index) in enumerate(SHARED, 1):
        for key in tr:
            tr[key][i] = poses[name][key][index]


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(src, first, only=ACTIONS - {LOW}, hook=lambda *args: step(*args, gpu))
        finally:
            gpu.close()
        actor, _ = subset(first, tuple(name for name, index in SHARED))
        poses = {c.name: tracks_for(actor, c) for c in actor.a.animations}
        refit(first, dst, only={DOWN, LOW}, hook=lambda *args: share(*args, poses))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

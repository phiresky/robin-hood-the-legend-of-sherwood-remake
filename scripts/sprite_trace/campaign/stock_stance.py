"""Fit the crossbow combat stance and footwork after stock_rungs."""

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
from stock_combat import KEYS
from stock_kick import tighten
from stock_playback import correct

LEFT = "StrafingLeftSword"
RIGHT = "StrafingRightSword"
STEPS = {LEFT, RIGHT}
STILL = (
    {"WaitingSword", "StrikingDownSword", "BeingHitSword", "BeingStunnedSword"}
    | set(KEYS)
    | {
        a + b + c + "Smalltalk"
        for a in ("Striking", "Parrying")
        for b in ("Low", "")
        for c in ("Right", "Left")
    }
)
ACTIONS = STILL | STEPS
# Initial boot centers from the dark part of the visual hull.
LEFT_TOES = ((8, 0, 3), (8, 0, 3), (8, 0, 2), (7, 1, -1), (7, 2, -2), (8.6, 0, 4))
RIGHT_TOES = (
    (-10, 1, 3),
    (-13, 1, 4),
    (-16, 0, 1),
    (-12, 0, 2),
    (-9, 0, 2),
    (-6, 0, 2.4),
)


def support(name, i):
    # The sprites reverse but the zero-distance key changes where the
    # feet exchange support. Offset each planted toe by the travel distance.
    k = i if name == LEFT else 5 - i
    rear = (
        (-10, 1, 2),
        (-13, 1, 2),
        (-16, 1, 2),
        (-12, 2.9, 1),
        (-9, 3, 1),
        (-7, 1, 2),
    )[k]
    front = ((8, 3, 3), (8, 3, 3), (11, 1, 0), (8, 1, 0), (5, 1, 0), (5, 1, 0))[k]
    if name == RIGHT:
        if k == 5:
            rear = (-10, 1, 2)
        if k >= 2:
            front = (12 - 3 * (k - 2), 1, 0)
    return rear, front


def strafe(gpu, bank, c, a, tr, px):
    if len(c.extras["frames"]) != 6 or not c.extras["loop"]:
        raise ValueError(c.name)
    for i in range(6):
        k = i if c.name == LEFT else 5 - i
        place_boot(a, tr, i, "Right", RIGHT_TOES[k], px, [-1, -3, 3])
        place_boot(a, tr, i, "Left", LEFT_TOES[k], px, [2, -3, 3])
    solve(gpu, bank, c, a, tr, 14)
    for _ in range(3):
        solve(gpu, bank, c, a, tr, 6)
        for i in range(6):
            rear, front = support(c.name, i)
            place_boot(a, tr, i, "Right", rear, px)
            place_boot(a, tr, i, "Left", front, px)


def stance(gpu, bank, c, a, tr, px):
    n = len(c.extras["frames"])
    # The menacing transition begins with a separate half step.
    step = None
    if "Menacing" in c.name and n == 3:
        step = KEYS[c.name].index(0)
    for i in range(n):
        if i == step:
            place_boot(a, tr, i, "Right", [-6, 4, 8], px, [-1, -3, 3])
            place_boot(a, tr, i, "Left", [8, 0, -1], px, [2, -3, 3])
        else:
            place_boot(a, tr, i, "Right", [-6, 0, 2], px, [-1, -3, 3])
            place_boot(a, tr, i, "Left", [8, 0, 4], px, [2, -3, 3])
    solve(gpu, bank, c, a, tr, 24)
    for i in range(n):
        if i != step:
            place_boot(a, tr, i, "Right", [-6, 0, 2.4], px)
            place_boot(a, tr, i, "Left", [8.6, 0, 4], px)


def fit(bank, c, a, tr, orig, gpu):
    method = strafe if c.name in STEPS else stance
    method(gpu, bank, c, a, tr, prop_scale(a, bank))
    tighten(bank, c, a, tr, orig)
    _crossbow(c.name, tr, len(c.extras["frames"]))


def join(bank, c, a, tr, orig, donors):
    # Retain the previous two-hand hold during the low block to avoid
    # finger intersections, and ease the reach into the high parry.
    n = len(c.extras["frames"])
    for key in tr:
        tr[key][:n] = donors[c.name][key][:n]
    if c.name == "ParryingLowLeftSmalltalk":
        for key in tr:
            if key[0].startswith(
                (
                    "LeftArm",
                    "LeftForeArm",
                    "LeftHand",
                    "RightArm",
                    "RightForeArm",
                    "RightHand",
                    "LeftShoulder",
                    "RightShoulder",
                    "Crossbow",
                    "Left crossbow",
                    "Right crossbow",
                )
            ):
                tr[key][2] = orig[key][2]
    if "ParryingSword" in c.name and n == 3:
        px = prop_scale(a, bank)
        i = 0 if c.name.startswith("TransitionWaiting") else 2
        ref = world(a, donors["WaitingSword"], 0)
        m = world(a, tr, i)
        h, r = a.names["LeftHand"], a.names["Hips"]
        d = ((ref[h, :3, 3] - ref[r, :3, 3]) - (m[h, :3, 3] - m[r, :3, 3])) * px
        correct(a, tr, i, px, a.transforms(), height(bank) / px, m, "Left", d * 0.16)
        tr["Crossbow", "translation"][i] += d * 0.075 / px
    _crossbow(c.name, tr, n)


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(src, first, only=ACTIONS, hook=lambda *args: fit(*args, gpu))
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

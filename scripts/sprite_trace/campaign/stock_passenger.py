"""Fit crossbow passengers behind their carriers after stock_close."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation as R

from batches import height
from carryfit import subset
from guard_parry import rotate_towards
from halberd import prop_scale
from inverse_pose import hook
from paired_depth import RAISE, SIDE, carrier_depths, covered, frames
from precision_feet import world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_kick import tighten
from stock_playback import correct, grasp
from stock_swing import grip

# Corrections to the rail center in pixels and its rotation in radians.
# The opening pose has too little visible wood to disambiguate the roll.
TRACE = (
    None,
    (0.0272, -0.2289, 0.1458, 0.0136, -0.0383, -0.06),
    (-1.4764, -0.4865, -0.0743, -0.0126, 0.0095, 0.0564),
    (-2.9949, 0.8134, 0.0761, 0.0039, 0.034, -0.0066),
    (-2.0017, -0.1378, -1.0978, -0.0033, 0.014, 0.0235),
)
# Glove centers in the sixteen headings. A missing target means both
# hands remain on the crossbow.
FREE = {
    "LittleJohn": (None, None, None, (4, 31, 20), (4, 37, 13)),
    "PeasantC": ((-16, 16, -11), (13, 24, 6), (14, 27, 3)),
}
LIFTS = {"BeingLifted" + suffix for suffix in FREE}
ACTIONS = {
    "Being" + act + suffix
    for act in ("Lifted", "Carried", "Dropped")
    for suffix in FREE
}


def fit(bank, c, a, tr, orig, src, root, prior, gpu):
    suffix = c.name.removeprefix("BeingLifted")
    targets = FREE[suffix]
    john = suffix == "LittleJohn"
    n = len(c.extras["frames"])
    if n != len(targets):
        raise ValueError(c.name)
    # Complete the passenger target only where the carrier's surface
    # actually conceals existing geometry. Otherwise the solver folds
    # limbs into the holes in the isolated passenger sprite.
    hidden = []
    stack = carrier_depths(root, prior, "LittleJohn" if john else "MerryManC", RAISE)
    if len(stack) != n:
        raise ValueError(c.name)
    for k, row in enumerate(frames(src, c.name, root, prior)):
        mask = np.stack([pic[:, :, 3] > 0 for _, pic, _ in row])
        z = np.stack([z for _, _, z in row])
        hidden.append(covered(stack[k], z, 6 if john else 12) & mask)
    cached = None

    def loss(p, w, images):
        nonlocal cached
        if cached is None:
            cached = images.copy()
            size = images.shape[-1]
            pad = (SIDE - size) // 2
            if pad < 0 or 2 * pad + size != SIDE:
                raise ValueError(images.shape)
            cached[np.stack(hidden)[:, :, pad : pad + size, pad : pad + size]] = 1
        return gpu(p, w, cached)

    px = prop_scale(a, bank)

    def free():
        for i, t in enumerate(targets):
            if t is None:
                continue
            w = world(a, tr, i)
            v = w[a.names["LeftGrasp"], :3, 3]
            rotate_towards(
                a, tr, i, w, "LeftShoulder", "Spine", v, np.array(t) / px, 0.45
            )
            w = world(a, tr, i)
            correct(
                a,
                tr,
                i,
                px,
                a.transforms(),
                height(bank) / px,
                w,
                "Left",
                np.array(t) - px * w[a.names["LeftGrasp"], :3, 3],
            )

    free()
    for _ in range(45):
        hook(bank, c, a, tr, {k: v.copy() for k, v in tr.items()}, loss=loss)
    if john:
        # The drop crosses these poses one tick faster than the lift.
        # Keep their root travel fixed while refitting the arms.
        hips = ("Hips", "translation")
        tr[hips][1:3] = orig[hips][1:3]
        for i in range(1, n):
            pos, rot = (("Crossbow", key) for key in ("translation", "rotation"))
            tr[pos][i] = orig[pos][i] + np.array(TRACE[i][:3]) / px
            tr[rot][i] = (
                R.from_rotvec(TRACE[i][3:]) * R.from_quat(orig[rot][i])
            ).as_quat()
            grip(
                a,
                tr,
                i,
                px,
                grasp(a, world(a, orig, i), orig, i, px)[:, 2],
                (0.018, 0.39),
            )
        for key in tr:
            tr[key][0] = orig[key][0]
        free()
    tighten(bank, c, a, tr, orig)
    _crossbow(c.name, tr, n)


def share(bank, c, a, tr, orig, poses):
    suffix = "LittleJohn" if c.name.endswith("LittleJohn") else "PeasantC"
    n = len(FREE[suffix])
    if len(c.extras["frames"]) != (1 if "Carried" in c.name else n):
        raise ValueError(c.name)
    ref = poses["BeingLifted" + suffix]
    for i in range(len(c.extras["frames"])):
        j = i if c.name in LIFTS else n - 1 - i
        for k in tr:
            tr[k][i] = ref[k][j]


def run(src, out, root, prior):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    with TemporaryDirectory() as tmp:
        first = Path(tmp) / src.name
        gpu = Renderer()
        try:
            refit(
                src,
                first,
                only=LIFTS,
                hook=lambda *args: fit(*args, src, root, prior, gpu),
            )
        finally:
            gpu.close()
        actor, _ = subset(first, tuple(LIFTS))
        poses = {c.name: tracks_for(actor, c) for c in actor.a.animations}
        refit(src, dst, only=ACTIONS, hook=lambda *args: share(*args, poses))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--root", type=Path, default=Path("../phase2"))
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = parser.parse_args()
    run(args.src, args.out, args.root, args.prior)

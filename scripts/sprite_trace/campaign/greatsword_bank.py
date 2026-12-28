"""Fit and screen the six two-handed swordsman uniforms against a shared rig."""

import argparse
from functools import partial
from pathlib import Path

import numpy as np

from archer_bank import fit, select
from guard_bank import solve
from passenger_gear import PHASES, SOURCE
from passenger_gear import fit as transport
from precision_feet import world
from repair_cast import refit
from repair_mounted import _dimensions, _hand
from spatial_lift import run as lift
from spatial_review import review
from spatial_splat import Renderer
from stock_lift import KEYS

BANK = "Soldier B00"


def trials(root, prior, work, select_only):
    src = root / "models" / (BANK + ".glb")
    paths = [work / name / src.name for name in ("mobile", "fixed", "late")]
    if not select_only:
        for i, (path, count) in enumerate(zip(paths, (10, 12, 14), strict=True)):
            fit(paths[0] if i == 2 else src, path, count, mobile=i == 0)
            review(
                root,
                prior,
                path.parent,
                bank=BANK,
                whole_bank=True,
                facings=(),
                paired=True,
                profile=BANK,
            )
    variants = [src.with_name(f"Soldier B0{i}.glb") for i in range(1, 6)]
    # The supporting hand is closer to the hilt on the second uniform
    # when the running stride ends. Keep that clip as a screened fallback.
    select(
        src,
        work / "screened" / src.name,
        paths,
        final_only=(),
        variants=variants,
        fallback={"TransitionRunningUprightWaitingUpright": variants[0]},
    )


def lower_arms(src, dst):
    # The body hangs over the carrier. Start the free hands below the
    # shoulders before fitting the first key, where the blade masks an arm.
    from inverse_lift import LIFT

    cache = {}
    gpu = Renderer()

    def step(bank, c, a, tr, orig):
        if c.name == LIFT:
            bind, h, px = _dimensions(a, bank)
            for side, xyz in (("Right", (-23, 23, 10)), ("Left", (-26, 27, -10))):
                _hand(a, bind, world(a, tr, 0), h, tr, 0, side, np.array(xyz) / px)
            solve(gpu, bank, c, a, tr, 24, mobile=True)
            cache.update({key: v.copy() for key, v in tr.items()})
        else:
            if not cache:
                raise ValueError("Expected lift before carry and drop")
            keys = KEYS[c.name]
            for key, v in tr.items():
                v[: len(keys)] = cache[key][list(keys)]

    try:
        refit(src, dst, only=set(KEYS), isolated=True, hook=step)
    finally:
        gpu.close()


def passengers(root, prior, work):
    name = BANK + ".glb"
    gear = work / "gear" / name
    refit(
        work / "shape" / name,
        gear,
        only=set(PHASES) | set(KEYS),
        hook=partial(transport, cache={}),
        references=(SOURCE,),
        isolated=True,
    )
    lift(gear, work / "lifts", 28, root, prior)
    lower_arms(work / "lifts" / name, work / "passengers" / name)
    review(
        root,
        prior,
        work / "passengers",
        bank=BANK,
        only=set(PHASES) | set(KEYS),
        facings=(0, 4, 8, 12),
        paired=True,
        profile=BANK,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--select-only", action="store_true")
    modes.add_argument("--passengers", action="store_true")
    args = p.parse_args()
    if args.passengers:
        passengers(args.root, args.prior, args.work)
    else:
        trials(args.root, args.prior, args.work, args.select_only)

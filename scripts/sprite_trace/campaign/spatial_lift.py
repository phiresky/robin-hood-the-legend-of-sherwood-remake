"""Fit one set of passenger poses for the lift, carry and reversed drop."""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from fidelity import embedded_frames
from inverse_pose import hook
from lift_john import PHASES
from pose_matches import signature
from repair_cast import refit, tracks_for
from spatial_review import review
from spatial_splat import Renderer
from stock_lift import KEYS


def fit(bank, actor, clip, raster, iterations):
    tr = {k: v.copy() for k, v in tracks_for(actor, clip).items()}
    images = None

    def loss(points, weights, masks):
        nonlocal images
        if images is None:
            images = masks
            if images.shape[-1] % 4:
                images = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
        return raster(points, weights, images)

    for _ in range(iterations):
        hook(bank, clip, actor, tr, {k: v.copy() for k, v in tr.items()}, loss=loss)
    return tr


def check_reverse(views, ref, keys):
    if len(views) != 16 or len(ref) != 16 or any(len(d) != len(keys) for d in views):
        return False
    return all(signature(views, k) == signature(ref, i) for k, i in enumerate(keys))


def run(src, dst, iterations, root, prior, *, shield=False):
    if iterations < 1 or dst.resolve() == src.parent.resolve():
        raise ValueError(
            "Use a positive iteration count and a distinct output directory"
        )
    bank = src.stem
    if shield and not bank.startswith("Soldier A"):
        raise ValueError("Shield fitting requires a Soldier A bank")
    actor, _ = subset(src)
    clips = {c.name: c for c in actor.a.animations}

    def frames(name):
        return embedded_frames(
            Path("CastViewer/assets"), bank, clips[name].extras["actionId"]
        )

    actions = {}
    poses = {}
    raster = Renderer()
    try:
        for group in (PHASES, KEYS):
            lift = next(name for name in group if name.startswith("BeingLifted"))
            if not set(group) <= clips.keys():
                continue
            reference = frames(lift)
            if not all(
                check_reverse(frames(name), reference, keys)
                for name, keys in group.items()
            ):
                print(bank, lift, "different source keys", flush=True)
                continue
            solution = fit(bank, actor, clips[lift], raster, iterations)
            if shield:
                from shield_fit import fit as fit_shield

                fit_shield(bank, clips[lift], actor, solution, raster)
            for name, keys in group.items():
                if solution.keys() != tracks_for(actor, clips[name]).keys():
                    raise ValueError(f"{bank}/{name}: incompatible tracks")
                actions[name] = keys
                poses[name] = solution
    finally:
        raster.close()
    if not actions:
        raise ValueError(f"{bank}: no matching passenger sequences")

    def apply(bank, c, actor, tr, original):
        keys = actions[c.name]
        for key in tr:
            tr[key][: len(keys)] = poses[c.name][key][list(keys)]

    dst.mkdir(parents=True, exist_ok=True)
    refit(src, dst / src.name, only=set(actions), isolated=True, hook=apply)
    review(
        root,
        prior,
        dst,
        bank=bank,
        only=set(actions),
        facings=(0, 4, 8, 12),
        paired=shield,
        profile=bank if shield else None,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--iterations", type=int, default=18)
    p.add_argument(
        "--shield",
        action="store_true",
        help="Fit Soldier A shield rotation and review with the carrier",
    )
    args = p.parse_args()
    run(args.src, args.out, args.iterations, args.root, args.prior, shield=args.shield)

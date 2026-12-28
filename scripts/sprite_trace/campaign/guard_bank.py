"""Fit one Guard B animation bank and verify its seams against all six uniforms.

Run from output/cast with a Guard B00 GLB whose two lift sequences are
already fitted. The output directory holds both the trial and the screened
animation bank. Run uniform_review.py on the screened bank to score colors.
"""

import argparse
import json
from pathlib import Path

import numpy as np

from carryfit import subset
from contour_bake import metrics
from inverse_pose import hook
from pixel_guard import rejected
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_review import review
from spatial_splat import Renderer

BANK = "Guard B00"
# Start from the variants with the least drift or the closest arrow grip.
DONORS = {
    "StandingUp": 1,
    "ExtractingArrowUpright": 5,
    "TransitionRaisingSword": 5,
    "TransitionLoweringSword": 5,
}
PLANT = (-14, 1.3, 2.4)
RIGHT = (PLANT, PLANT, PLANT, (-14, 7, 3), (-15, 14, 7), (-11, 20, 6), (-8, 22, 0))


def solve(gpu, bank, clip, a, tr, iterations, **options):
    images = None

    def loss(points, weights, masks):
        nonlocal images
        if images is None:
            images = masks
            if images.shape[-1] % 4:
                images = np.pad(images, ((0, 0), (0, 0), (1, 1), (1, 1)))
        return gpu(points, weights, images)

    for _ in range(iterations):
        before = {key: v.copy() for key, v in tr.items()}
        hook(bank, clip, a, tr, before, loss=loss, short_transition=True, **options)


def steady_feet(a, tr, n):
    poses = [world(a, tr, k) for k in range(n)]
    for foot in ("LeftToeBase", "RightToeBase"):
        points = np.array([m[a.names[foot], :3, 3] for m in poses])
        # Preserve the pivot and vertical clearance while reducing slip.
        delta = (points.mean(0) - points) * 0.28
        delta[:, 1] = 0
        for k, m in enumerate(poses):
            for key, quat in _place(a, m, foot, delta[k]).items():
                tr[key][k] = quat


def seed(src, dst, inputs, gpu):
    donors = {}
    for i in sorted(set(DONORS.values())):
        a, _ = subset(inputs[i], tuple(DONORS))
        for c in a.a.animations:
            if DONORS.get(c.name) == i:
                donors[c.name] = (c.extras, tracks_for(a, c))

    def apply(bank, c, a, tr, original):
        extras, values = donors[c.name]
        if extras != c.extras or tr.keys() != values.keys():
            raise ValueError(f"Incompatible donor for {c.name}")
        tr.update({key: v.copy() for key, v in values.items()})
        solve(gpu, bank, c, a, tr, 8)
        n = len(c.extras["frames"])
        if c.name.startswith("Transition"):
            steady_feet(a, tr, n)
        elif c.name == "StandingUp":
            if n != len(RIGHT):
                raise ValueError("Unexpected rise timing")
            bind, h, px = _dimensions(a, bank)
            for k, target in enumerate(RIGHT):
                _hand(a, bind, world(a, tr, k), h, tr, k, "Right", np.array(target) / px)

    refit(src, dst, only=set(DONORS), hook=apply)


def improved(scores):
    before, after = [metrics(v.reshape(-1, 9)) for v in scores]
    return after["loss"] < before["loss"] and after["iou"] >= before["iou"]


def select(src, trial, dest, inputs):
    actor, _ = subset(trial, ("",))
    clips = {c.name: c for c in actor.a.animations}
    changed = json.loads(trial.with_suffix(".json").read_bytes())
    with np.load(trial.parent / "scores.npz") as scores:
        approved = {
            name for name in changed
            if name not in DONORS and name != "WaitingUpright" and improved(scores[name])
        }

    def apply(bank, c, a, tr, original):
        tr.update(tracks_for(actor, clips[c.name]))

    # Recheck shared endpoints after restoring any rejected neighbors.
    while True:
        refit(src, dest, only=approved, hook=apply)
        bad = {}
        for path in inputs:
            bad.update(rejected(path.stem, path, dest))
        if not bad:
            break
        if not approved.intersection(bad):
            raise ValueError(bad)
        approved -= bad.keys()
    (dest.parent / "accepted.json").write_text(json.dumps(sorted(approved)))


def run(src, out, root, prior):
    trial = out / "trial" / src.name
    base = out / "seed" / src.name
    dest = out / src.name
    inputs = [root / "models" / f"Guard B0{i}.glb" for i in range(6)]
    if src.stem != BANK or any(
        p.resolve() in {v.resolve() for v in [src, *inputs]} for p in (trial, base, dest)
    ):
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    for p in (trial, base):
        p.parent.mkdir(parents=True, exist_ok=True)
    actor, _ = subset(src, ("",))
    names = {
        c.name for c in actor.a.animations
        if c.name != "WaitingHidden"
        and not c.name.startswith(("BeingCarried", "BeingDropped", "BeingLifted"))
    }
    gpu = Renderer()
    try:
        seed(src, base, inputs, gpu)

        def fit(bank, c, a, tr, original):
            solve(gpu, bank, c, a, tr, 3)

        refit(src, trial, only=names, hook=fit)
    finally:
        gpu.close()
    review(root, prior, trial.parent, bank=BANK, whole_bank=True, paired=True, facings=())
    select(base, trial, dest, inputs)
    review(root, prior, out, bank=BANK, whole_bank=True, paired=True, facings=())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = p.parse_args()
    run(args.src, args.out, args.root, args.prior)

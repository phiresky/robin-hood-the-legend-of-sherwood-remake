"""Run the archer pose trials or assemble screened, scored candidates."""

import argparse
import json
from pathlib import Path

import numpy as np

from archer_contacts import SOURCES
from archer_draw import run as draw
from carryfit import subset
from contour_bake import metrics
from guard_bank import improved, solve
from pixel_guard import rejected
from repair_cast import refit, tracks_for
from spatial_review import review
from spatial_splat import Renderer

PASSENGER = ("BeingLifted", "BeingCarried", "BeingDropped")


def fit(src, dst, iterations, *, mobile=False):
    model, _ = subset(src, ("",))
    names = {
        c.name
        for c in model.a.animations
        if c.name != "WaitingHidden" and not c.name.startswith(PASSENGER)
    }
    gpu = Renderer()
    try:

        def step(bank, c, actor, tr, orig):
            solve(gpu, bank, c, actor, tr, iterations, mobile=mobile)

        refit(src, dst, only=names, hook=step)
    finally:
        gpu.close()


def select(src, dst, trials, *, final_only=SOURCES, variants=(), fallback=None):
    """Retest seams after splicing. Fall back to the next safe whole clip."""
    options = {}
    donors = []
    if fallback:
        for name, path in fallback.items():
            actor, _ = subset(path, (name,))
            clip = next(c for c in actor.a.animations if c.name == name)
            options[name] = [(float("inf"), len(donors))]
            donors.append({name: (clip.extras, tracks_for(actor, clip))})
    for i, trial in enumerate(trials):
        index = len(donors)
        failures = json.loads((trial.parent / "guard.json").read_text())
        with np.load(trial.parent / "scores.npz") as scores:
            actor, _ = subset(trial, tuple(scores.files))
            donors.append(
                {
                    c.name: (c.extras, tracks_for(actor, c))
                    for c in actor.a.animations
                    if c.name in scores
                }
            )
            for name, values in scores.items():
                if (
                    name in failures
                    or name.startswith(PASSENGER)
                    or (final_only and (name in final_only) != (i == len(trials) - 1))
                ):
                    continue
                if improved(values):
                    loss = metrics(values[1].reshape(-1, 9))["loss"]
                    options.setdefault(name, []).append((loss, index))
    while True:
        chosen = {name: min(v)[1] for name, v in options.items() if v}
        if missing := set(final_only) - chosen.keys():
            raise ValueError("Incomplete final pass", missing)

        def apply(bank, c, a, tr, orig, chosen=chosen):
            extras, other = donors[chosen[c.name]][c.name]
            if extras != c.extras or tr.keys() != other.keys():
                raise ValueError(c.name)
            tr.update(other)

        refit(src, dst, only=set(chosen), hook=apply)
        bad = rejected(src.stem, src, dst)
        for variant in variants:
            bad.update(rejected(variant.stem, variant, dst))
        if not bad:
            break
        if not bad.keys() & chosen.keys():
            raise ValueError(bad)
        for name in bad.keys() & chosen.keys():
            options[name].remove(min(options[name]))
    dst.with_suffix(".choices").write_text(json.dumps(chosen))


def run(root, prior, work, select_only):
    src = root / "models" / "Archer00.glb"
    trials = [work / name / src.name for name in ("early", "late", "draw")]
    early, _, aim = trials
    if not select_only:
        for i, path in enumerate(trials):
            if i == 2:
                draw(early, aim)
            else:
                fit(early if i else src, path, 15 if i else 9)
            review(
                root,
                prior,
                path.parent,
                bank=src.stem,
                whole_bank=i != 2,
                only=set(SOURCES) if i == 2 else None,
                facings=(),
                paired=True,
                profile=src.stem,
            )
    select(src, work / "screened" / src.name, trials)


def passengers(work, root, prior):
    from functools import partial

    from passenger_gear import PHASES, SOURCE
    from passenger_gear import fit as transport
    from spatial_lift import run as lift

    name = "Archer00.glb"
    equipped = work / "passenger-gear" / name
    refit(
        work / "motion" / name,
        equipped,
        only=set(PHASES),
        hook=partial(transport, cache={}),
        references=(SOURCE,),
        isolated=True,
    )
    lift(equipped, work / "passengers", 28, root, prior)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--select-only", action="store_true")
    p.add_argument(
        "--passengers",
        action="store_true",
        help="Fit the lift sequences after the motion pass",
    )
    args = p.parse_args()
    if args.passengers:
        passengers(args.work, args.root, args.prior)
    else:
        run(args.root, args.prior, args.work, args.select_only)

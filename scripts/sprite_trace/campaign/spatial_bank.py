"""Refit the remaining Crossbowman poses after the twelve-action pilot."""

import argparse
import json
from pathlib import Path

import numpy as np

from carryfit import subset
from contour_bake import metrics
from inverse_pose import hook as pose_hook
from pixel_guard import rejected
from reconstruct_score import _catalog
from repair_cast import refit, tracks_for
from spatial_pilot import BANK, CLIPS, fit_clip
from spatial_splat import Renderer


def run(src, out, *, refine=False, iterations=1):
    if iterations < 1 or (not refine and iterations != 1):
        raise ValueError(
            "Repeated solves require refinement and a positive iteration count"
        )
    if src.stem != BANK:
        raise ValueError(src.stem)
    out.mkdir(parents=True, exist_ok=True)
    dst = out / src.name
    names = set(_catalog()[BANK]["actions"]) - set(CLIPS) - {"WaitingHidden"}
    if refine:
        names.update(CLIPS)
        names = {
            a
            for a in names
            if not a.startswith(("BeingCarried", "BeingLifted", "BeingDropped"))
        }
        # Preserve calibrated fall tracks when the input includes the restoration.
        from stock_fall import ACTIONS as falls

        rest, _ = subset(src, ("BeingDeadFallenBack",))
        if any(("Crossbow", "scale") in tracks_for(rest, c) for c in rest.a.animations):
            names -= falls
    raster = Renderer()

    def step(bank, clip, actor, tr, original):
        print(clip.name, flush=True)
        if not refine and clip.name == "WaitingUprightBored":
            ref = next(c for c in actor.a.animations if c.name == "WaitingUpright")
            for key, track in tracks_for(actor, ref).items():
                if key in tr:
                    tr[key][:] = track
            return
        stack = None

        def loss(points, weights, masks):
            nonlocal stack
            if stack is None:
                stack = masks
                if stack.shape[-1] % 4:
                    stack = np.pad(stack, ((0, 0), (0, 0), (1, 1), (1, 1)))
            return raster(points, weights, stack)

        if (
            refine
            and clip.name.startswith("Transition")
            and len(clip.extras["frames"]) == 2
        ):
            pose_hook(bank, clip, actor, tr, original, loss=loss, short_transition=True)
        elif refine and clip.name in (
            "LeaningOut",
            "TransitionWaitingUprightSitting",
            "TransitionSittingWaitingUpright",
        ):
            pose_hook(
                bank,
                clip,
                actor,
                tr,
                original,
                loss=loss,
                upper_only=clip.name != "LeaningOut",
                lock_ends=True,
            )
        else:
            fit_clip(bank, clip, actor, tr, original, loss=loss)

    def solve(bank, clip, actor, tr, original):
        step(bank, clip, actor, tr, original)
        for _ in range(1, iterations):
            step(bank, clip, actor, tr, {key: v.copy() for key, v in tr.items()})

    try:
        refit(src, dst, only=names, hook=solve)
    finally:
        raster.close()
    failures = rejected(BANK, src, dst)
    (out / "delta_guard.json").write_text(json.dumps(failures, indent=2))
    print(failures)


def improvement(base, new):
    a, b = [metrics(v.reshape(-1, 9)) for v in (base, new)]
    if b["loss"] >= a["loss"] or b["iou"] < a["iou"]:
        return False
    return all(
        metrics(y)["loss"] - metrics(x)["loss"] < 0.006
        for x, y in zip(base, new, strict=True)
    )


def select(src, trial, out, installed, *, variants=(), preserve=()):
    """Retain whole animations only and retest seams with adjacent clips."""
    out.mkdir(parents=True, exist_ok=True)
    dst = out / src.name
    candidate = trial / src.name
    references = (src, installed, *variants)
    if dst.resolve() in {p.resolve() for p in (*references, candidate)}:
        raise ValueError("Use a separate output directory")
    changed = json.loads(candidate.with_suffix(".json").read_bytes())
    with (
        np.load(src.parent / "scores.npz") as base,
        np.load(trial / "scores.npz") as new,
    ):
        if set(base) != set(new) or set(changed) - set(new):
            raise ValueError("Need whole-bank scores for both models")
        approved = {
            name for name in changed
            if name not in preserve and improvement(base[name][1], new[name][1])
        }
    actor, _ = subset(candidate, ("",))
    actions = {c.name: c for c in actor.a.animations}

    def apply(bank, clip, model, tr, original):
        source = actions[clip.name]
        if source.extras != clip.extras:
            raise ValueError(clip.name)
        tracks = tracks_for(actor, source)
        if tracks.keys() != tr.keys():
            raise ValueError(clip.name)
        tr.update(tracks)

    dropped = {}
    while True:
        refit(src, dst, only=approved, hook=apply)
        failures = {}
        for path in references:
            failures.update(rejected(path.stem, path, dst))
        if not failures:
            break
        affected = approved.intersection(failures)
        if not affected:
            raise ValueError(failures)
        approved -= affected
        dropped.update({name: failures[name] for name in affected})
    report = {
        "approved": sorted(approved),
        "motion_rejections": dropped,
        "score_rejections": sorted(set(changed) - approved - set(dropped) - set(preserve)),
        "preserved": sorted(set(changed).intersection(preserve)),
    }
    (out / "selection.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--select", type=Path, help="Directory containing scored trial GLB")
    p.add_argument("--models", type=Path, default=Path("../phase2/models"))
    p.add_argument("--refine", action="store_true")
    p.add_argument("--iterations", type=int, default=1)
    a = p.parse_args()
    if a.select:
        select(a.src, a.select, a.out, a.models / a.src.name)
    else:
        run(a.src, a.out, refine=a.refine, iterations=a.iterations)

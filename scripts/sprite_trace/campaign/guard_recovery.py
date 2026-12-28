"""Fit Guard B falls and recoveries after guard_parry.py.

Use --refine to run a screened three-pass refinement on the remaining
actions first. That option needs whole-bank paired scores beside the input.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_bank import BANK, DONORS, solve
from guard_parry import LENGTHS
from pixel_guard import rejected
from precision_feet import _place, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand
from spatial_bank import select
from spatial_review import review
from spatial_splat import Renderer

FALL = "FallingBackUpright"
FALLS = {FALL, "FallingBackSword"}
RISE = "StandingUpSword"
ACTIONS = FALLS | {RISE, "BeingUnconscious", "BeingUnconsciousSword"}
# Right arm swing reconstructed from front, rear and side silhouettes.
SWING = (
    (-8, 24.5, 10.5), (-10, 35, 12), (-13, 38, 10),
    (-9, 41.5, 4), (-10, 24, 2), (-13, 11, 1),
)


def settle(a, tr):
    # Ease the abrupt shoulder turn as the left hand lifts the spear.
    q = tr["LeftArm", "rotation"]
    start, end = Rotation.from_quat(q[:2])
    delta = (end.inv() * start).as_rotvec()
    q[1] = (end * Rotation.from_rotvec(0.045 * delta)).as_quat()
    # Reduce slip on either side of the planted left foot.
    f = a.names["LeftToeBase"]
    for i, j in ((2, 3), (5, 4)):
        pose = world(a, tr, i)
        offset = 0.28 * (world(a, tr, j)[f, :3, 3] - pose[f, :3, 3])
        offset[1] = 0
        for key, value in _place(a, pose, "LeftToeBase", offset).items():
            tr[key][i] = value


def recover(src, dst, gpu):
    actor, _ = subset(src, ("",))
    clips = {c.name: c for c in actor.a.animations}
    up = tracks_for(actor, clips["StandingUp"])
    down = tracks_for(actor, clips[FALL])
    down = {key: value.copy() for key, value in down.items()}
    solve(gpu, BANK, clips[FALL], actor, down, 8)
    bind, h, px = _dimensions(actor, BANK)
    for k, point in enumerate(SWING):
        _hand(actor, bind, world(actor, down, k), h, down, k, "Right", np.array(point) / px)

    def apply(bank, clip, a, tr, original):
        n = len(clip.extras["frames"])
        if n != (7 if clip.name in FALLS or clip.name == RISE else 1):
            raise ValueError(f"Unexpected timing for {clip.name}")
        if clip.name in FALLS:
            if clip.name != FALL:
                solve(gpu, bank, clip, a, tr, 8)
                _hand(a, bind, world(a, tr, 0), h, tr, 0, "Right", np.array(SWING[0]) / px)
            # All directions agree from the second frame through impact.
            start = 0 if clip.name == FALL else 1
            for key in up:
                tr[key][start:6] = down[key][start:6]
                tr[key][6] = up[key][0]
        elif clip.name == RISE:
            for key in up:
                tr[key][:5] = up[key][:5]
            settle(a, tr)
        else:
            # The unconscious holds are identical to the landing, including
            # the spear. Some exports are missing its transform channels.
            for key, values in up.items():
                tr[key] = values[:2].copy()

    refit(src, dst, only=ACTIONS, hook=apply)


def refine(src, out, gpu, root, prior, models):
    trial = out / "trial" / src.name
    trial.parent.mkdir(parents=True, exist_ok=True)
    actor, _ = subset(src, ("",))
    skip = set(DONORS) | set(LENGTHS) | ACTIONS | {"WaitingUpright", "WaitingHidden"}
    actions = {
        c.name for c in actor.a.animations
        if c.name not in skip
        and not c.name.startswith(("BeingCarried", "BeingDropped", "BeingLifted"))
    }

    def apply(bank, clip, a, tr, original):
        solve(gpu, bank, clip, a, tr, 3)

    refit(src, trial, only=actions, hook=apply)
    review(root, prior, trial.parent, bank=BANK, whole_bank=True, paired=True, facings=())
    select(src, trial.parent, out / "screened", models[0], variants=models[1:])
    return out / "screened" / src.name


def run(src, out, root, prior, repeat):
    models = [root / "models" / f"Guard B0{i}.glb" for i in range(6)]
    dest = out / src.name
    if src.stem != BANK or dest.resolve() in {src.resolve(), models[0].resolve()}:
        raise ValueError("Use a Guard B00 GLB and a separate output directory")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out) as folder:
        candidate = Path(folder) / src.name
        gpu = Renderer()
        try:
            if repeat:
                src = refine(src, out, gpu, root, prior, models)
            recover(src, candidate, gpu)
        finally:
            gpu.close()
        for path in [src, *models]:
            failures = rejected(path.stem, path, candidate)
            if failures:
                raise ValueError(path, failures)
        candidate.replace(dest)
        candidate.with_suffix(".json").replace(dest.with_suffix(".json"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    p.add_argument("--prior", type=Path, default=Path("../inverse"))
    p.add_argument("--refine", action="store_true")
    args = p.parse_args()
    run(args.src, args.out, args.root, args.prior, args.refine)

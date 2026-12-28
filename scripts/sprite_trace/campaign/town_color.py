"""Recover the residual body colors after the RobinTown pose and cloth fits."""

import argparse
from pathlib import Path

from carryfit import subset
from fastbake import STYLES, Fast, height
from inverse_texture import _fit, _observe, _recolor, _replace, aligned_training
from town_archery import read

FOCUS = ["WaitingUpright", "Rolling", "ExecutingSword"]
EXCLUDE = [
    "ClimbingLadderUp",
    "FallingBackSword",
    "ParryingLowSword",
    "ParryingSword",
    "RunningUpright",
    "ShootingWithBow",
    "StandingUpSword",
    "StrafingRightSword",
    "StrikingStraightStrongSword",
    "TransitionCrouchingUp",
    "WalkingCrouched",
    "WalkingUpright",
]


def refine(src, dst, prior, scores):
    if (
        src.name != "RobinTown.glb"
        or src.resolve() == dst.resolve()
        or (dst.exists() and dst.samefile(src))
    ):
        raise ValueError("Provide RobinTown.glb and a separate output")
    bank = src.stem
    dst.parent.mkdir(exist_ok=True, parents=True)
    lighting = read(prior, bank, "light")
    lighting["lut"] = read(prior, bank, "surface")["lighting"]["lut"]
    # Reserve the locomotion, combat and transition checks, including identical poses.
    training = aligned_training(bank, scores, EXCLUDE + FOCUS, limit=108, minimum=0.74)
    actor, doc = subset(src, tuple(training) + tuple(FOCUS))
    ras = Fast(bank, height(bank), 1, style=STYLES[lighting["style"]], model=actor)
    for n in FOCUS:
        training[n] = list(range(len(ras.clips[n].extras["frames"])))

    def observe():
        for name, keys in training.items():
            for obs in _observe(bank, ras, {name: keys}, lighting, True, True):
                # Prevent the many similar upright poses overwhelming the rare views.
                if name in FOCUS:
                    obs[-1][:] *= 7
                yield obs

    corr = _fit(actor, observe(), True)
    _replace(actor, doc, _recolor(actor, (corr * 1.35).clip(-0.43, 0.44)), dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--prior", type=Path, default=Path("../inverse"))
    args = parser.parse_args()
    refine(args.src, args.dst, args.prior, args.src.parent / "scores.npz")

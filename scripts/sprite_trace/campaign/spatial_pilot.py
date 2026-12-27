"""Refit the Crossbowman pilot, holding out every fourth heading."""

import argparse
import json
import time
from functools import partial
from pathlib import Path

from inverse_pose import hook
from pixel_guard import rejected
from repair_cast import refit
from spatial_splat import Renderer, check

BANK = "Crossbowman00"
CLIPS = (
    "WaitingUpright",
    "WalkingUpright",
    "RunningUpright",
    "StandingUpBow",
    "StandingUpSword",
    "WalkingAlerted",
    "ClimbingLadderUp",
    "Rolling",
    "ExecutingSword",
    "StrikingRoundRightSword",
    "DyingSword",
    "WaitingAlerted",
)


def fit_clip(bank, clip, actor, tr, original, *, loss):
    hook(bank, clip, actor, tr, original, loss=loss)
    if clip.name.startswith("ClimbingLadder"):
        end = len(clip.extras["frames"]) - 1
        for key in original:
            tr[key][[0, end]] = original[key][[0, end]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    render = Renderer()
    try:
        check(render)
    finally:
        render.close()
    src = args.source / (BANK + ".glb")
    for label, amount in (
        [("full", 1.0)] if args.full else [("control", 0.0), ("spatial", 1.0)]
    ):
        render = Renderer(
            amount, range(16) if args.full else [d for d in range(16) if d % 4]
        )
        folder = args.out / label
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder / src.name
        start = time.monotonic()
        try:
            refit(
                src,
                dst,
                only=set(CLIPS),
                hook=partial(fit_clip, loss=render),
                isolated=True,
            )
        finally:
            render.close()
        verdict = rejected(BANK, src, dst)
        (folder / "guard.json").write_text(json.dumps(verdict))
        print(label, time.monotonic() - start, verdict, flush=True)


if __name__ == "__main__":
    main()

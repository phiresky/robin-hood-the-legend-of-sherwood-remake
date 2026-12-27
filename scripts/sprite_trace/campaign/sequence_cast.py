"""Refit shared locomotion, combat and interaction clips per character."""

import argparse
import csv
from pathlib import Path

import sequence_fit
import sequence_pair
import sequence_shape
from finish_cast import run_pass
from precision_cast import appearance, regressions

COMMON = {
    "WaitingUpright",
    "WalkingUpright",
    "RunningUpright",
    "WaitingSword",
    "WaitingAlerted",
    "WalkingAlerted",
    "RunningAlerted",
    "WalkingSword",
    "WaitingCrouched",
    "WalkingCrouched",
    "TransitionRaisingSword",
    "TransitionLoweringSword",
    "ParryingSword",
    "StrikingStraightSword",
    "ShootingWithBow",
    "AimingWithBow",
    "TransitionEquipBow",
    "TransitionUnequipBow",
}


def select(bank, actions, baseline):
    paired, solve_pair, refs = sequence_pair.select(bank, actions)
    targets = {
        name for name in COMMON & actions if 1 <= int(baseline[name]["poses"]) <= 32
    }
    if bank.startswith("Knight") or bank == "Longchamp Dead":
        targets.clear()

    def solve(bank, clip, actor, tracks, original):
        if clip.name in paired:
            solve_pair(bank, clip, actor, tracks, original)
        else:
            sequence_fit.repair(bank, clip, actor, tracks, original)

    return targets | paired, solve, refs


def run(bank, prior, root):
    with (prior / "temporal.csv").open() as stream:
        baseline = {
            row["action"]: row for row in csv.DictReader(stream) if row["bank"] == bank
        }
    if not baseline:
        raise ValueError(f"No temporal baseline for {bank}")
    run_pass(
        bank,
        prior,
        root,
        "joint",
        lambda b, a: select(b, a, baseline),
        screen=lambda candidate: regressions(candidate, baseline),
    )
    if bank in sequence_shape.BANKS:
        appearance(bank, root, sequence_shape.prepare)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("banks", nargs="+")
    args = parser.parse_args()
    for bank in args.banks:
        run(bank, args.prior, args.root)

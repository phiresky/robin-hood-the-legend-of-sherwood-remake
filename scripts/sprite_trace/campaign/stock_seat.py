"""Seat the crossbow in the existing grip after stock_passenger."""

import argparse
from pathlib import Path

import numpy as np

from halberd import prop_scale
from precision_feet import world
from repair_cast import refit
from stock_playback import axes, distance, grasp

# Native pixels along the local rail. Keep a single grip per action.
# Calibrated on even headings, checked separately on odd headings.
OFFSETS = {
    1: (
        "BeingDead",
        "BeingDeadBow",
        "BeingDeadSword",
        "BeingStrangled",
        "ClimbingLadderDown",
        "ClimbingLadderDownAlerted",
        "ClimbingLadderUp",
        "ClimbingLadderUpAlerted",
        "DyingBow",
        "DyingSword",
        "DyingUpright",
        "ParryingLowSword",
        "Placeholder155",
        "Pointing",
        "ShootingWithBow",
        "ShootingWithBowUp",
        "TakingNet",
        "TransitionUnloadBow",
        "TransitionWaitingAlertedWaitingUpright",
        "TransitionWaitingCrouchedClimbingLadderDown",
        "TransitionWaitingUprightClimbingLadderDownAlerted",
    ),
    2: (
        "AimingWithBow",
        "AimingWithBowUp",
        "BeingHitSword",
        "LookingRight",
        "ParryingLeftSmalltalk",
        "ParryingLowLeftSmalltalk",
        "Rolling",
        "TransitionLoweringBowLeaningOut",
        "TransitionRaisingBowLeaningOut",
        "TransitionRunningUprightWalkingUpright",
        "TransitionWaitingAlertedRunningAlerted",
        "TransitionWaitingUprightRunningUpright",
        "TransitionWaitingUprightWaitingAlerted",
        "TransitionWaitingUprightWalkingUpright",
        "TransitionWalkingAlertedRunningAlerted",
        "TransitionWalkingAlertedWaitingAlerted",
        "TransitionWalkingUprightRunningUpright",
        "TransitionWalkingUprightWaitingUpright",
        "WalkingBackwardsSword",
        "WalkingSword",
    ),
    3: (
        "AimingWithBowLeaningOut",
        "FallingInHole",
        "GettingFreeFromWasp",
        "ParryingRightSmalltalk",
        "ShootingWithBowLeaningOut",
        "StrikingStraightStrongSword",
        "StrikingStraightSword",
        "TransitionClimbingLadderDownWaitingUpright",
        "TransitionClimbingLadderDownWaitingUprightAlerted",
        "TransitionEquipBow",
        "TransitionLoweringSword",
        "TransitionRaisingSword",
        "TransitionRunningAlertedWaitingAlerted",
        "TransitionRunningAlertedWalkingAlerted",
        "TransitionRunningUprightWaitingUpright",
        "TransitionUnequipBow",
        "TransitionWaitingAlertedWalkingAlerted",
        "TransitionWaitingUprightClimbingLadderUp",
        "TransitionWaitingUprightClimbingLadderUpAlerted",
        "Turning",
        "TurningAlerted",
        "WaitingAlerted",
        "WalkingAlerted",
        "WalkingStairsAlerted",
    ),
    4: (
        "GatheringSoldiers",
        "ParryingLowRightSmalltalk",
        "ParryingSword",
        "RunningUpright",
        "TransitionLoweringBow",
        "TransitionRaisingBow",
        "TransitionWaitingAlertedWaitingUprightOfficer",
        "TransitionWaitingUprightBoredWaitingUpright",
        "TransitionWaitingUprightWaitingUprightBored",
        "WaitingSword",
        "WaitingUpright",
        "WaitingUprightBored",
        "WalkingStairs",
        "WalkingUpright",
        "Weeping",
    ),
}
SEAT = {name: shift for shift, names in OFFSETS.items() for name in names}
PARTS = ("Crossbow", "Left crossbow string", "Right crossbow string", "Crossbow bolt")


def seat(tr, i, px, local, shift):
    before = distance(local)
    after = distance(local + [0, 0, shift])
    held = before <= 2
    if (
        not held.any()
        or not np.array_equal(held, after <= 2)
        or after[held].max() > max(1.7, before[held].max() + 1e-5)
    ):
        raise ValueError(f"Unsafe grip at frame {i}")
    delta = axes(tr, i)[:, 2] * shift / px
    for part in PARTS:
        if (part, "scale") in tr and tr[part, "scale"][i].any():
            tr[part, "translation"][i] -= delta


def fit(bank, clip, a, tr, orig):
    px = prop_scale(a, bank)
    for i in range(len(clip.extras["frames"])):
        if not tr["Crossbow", "scale"][i].any():
            raise ValueError(f"Missing stock in {clip.name} at {i}")
        local = grasp(a, world(a, tr, i), tr, i, px)
        seat(tr, i, px, local, SEAT[clip.name])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    refit(args.src, args.out / args.src.name, only=set(SEAT), hook=fit)

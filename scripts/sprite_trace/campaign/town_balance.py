"""Refine RobinTown's motions after synchronizing paired lifts."""

import argparse
from pathlib import Path

import numpy as np

from guard_bank import solve
from hand_intersections import audit
from pixel_guard import rejected
from repair_cast import refit, validate
from spatial_splat import Renderer

# Per-action choices measured over all native views. Keep WaitingUpright
# unchanged since it sets the floor for all other actions.
MOBILE = {
    "AimingWithBow",
    "AimingWithBowUp",
    "BeingDead",
    "BeingDeadBow",
    "BeingDeadFallenBack",
    "BeingDeadFallenBackBow",
    "BeingDeadFallenBackSword",
    "BeingDeadSword",
    "BeingHitSword",
    "BeingStunnedSword",
    "BeingUnconscious",
    "BeingUnconsciousBow",
    "BeingUnconsciousSword",
    "BeingWeakSword",
    "ClimbingDownFromShoulders",
    "ClimbingLadderDown",
    "DyingBow",
    "DyingCrouched",
    "DyingSword",
    "ExtractingArrowBow",
    "ExtractingArrowCrouched",
    "ExtractingArrowSword",
    "ExtractingArrowUpright",
    "FallingBackBow",
    "FallingBackCrouched",
    "FallingBackSword",
    "FallingBackUpright",
    "Hitting",
    "JumpingLong",
    "ParryingLeftSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "ParryingRightSmalltalk",
    "ParryingSword",
    "Paying",
    "Provoking",
    "Rolling",
    "Searching",
    "SearchingCrouched",
    "ShootingWithBow",
    "ShootingWithBowUp",
    "StandingUp",
    "StrikingLeftSmalltalk",
    "StrikingLeftSword",
    "StrikingLowLeftSmalltalk",
    "StrikingRightSmalltalk",
    "StrikingRightSword",
    "StrikingRoundRightSword",
    "StrikingSemiroundRightSword",
    "StrikingStraightStrongSword",
    "StrikingStraightSword",
    "Taking",
    "TakingCrouched",
    "ThrowingPurse",
    "TransitionClimbingLadderDownWaitingUpright",
    "TransitionJumpingLongWaitingUpright",
    "TransitionLoweringBow",
    "TransitionRaisingBow",
    "TransitionRunningUprightWalkingCrouched",
    "TransitionWaitingCrouchedClimbingLadderDown",
    "TransitionWaitingCrouchedWalkingCrouched",
    "TransitionWaitingOnShouldersJumpingLong",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightJumpingLong",
    "TransitionWaitingUprightRunningUpright",
    "TransitionWaitingUprightWaitingUprightBored",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingCrouchedRunningUpright",
    "TransitionWalkingCrouchedWaitingCrouched",
    "TransitionWalkingCrouchedWalkingUpright",
    "TransitionWalkingUprightWaitingUpright",
    "TransitionWalkingUprightWalkingCrouched",
    "Turning",
    "WaitingOnShoulders",
    "WaitingUprightBored",
    "WaitingUprightBoredRandom",
    "WalkingBackwardsSword",
    "WriggleUnderNet",
}
LOCKED = {
    "ClimbingLadderUp",
    "ClimbingWallDown",
    "ClimbingWallUp",
    "DyingUpright",
    "HittingTarget",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingWallDownWaitingUpright",
    "TransitionClimbingWallUpWaitingCrouched",
    "TransitionEquipBow",
    "TransitionJumpingLongSwordWaitingSword",
    "TransitionJumpingUpWaitingCrouched",
    "TransitionLoweringSword",
    "TransitionParryingSwordWaitingSword",
    "TransitionRaisingSword",
    "TransitionRunningUprightWaitingUpright",
    "TransitionRunningUprightWalkingUpright",
    "TransitionWaitingCrouchedClimbingWallDown",
    "TransitionWaitingCrouchedClimbingWallDownCrenel",
    "TransitionWaitingCrouchedJumpingDown",
    "TransitionWaitingOnShouldersJumpingUp",
    "TransitionWaitingSwordJumpingLongSword",
    "TransitionWaitingSwordParryingSword",
    "TransitionWaitingUprightClimbingLadderUp",
    "TransitionWaitingUprightJumpingUp",
    "WaitingCrouched",
    "WaitingSword",
    "WalkingStairs",
    "WalkingUpright",
}
UPPER = {
    "StrikingRoundLeftSword",
    "StrikingSemiroundLeftSword",
    "TransitionClimbingWallUpWaitingCrouchedCrenel",
    "TransitionJumpingDownWaitingCrouched",
    "TransitionWaitingUprightClimbingWallUp",
    "TransitionWalkingUprightRunningUpright",
}
PLANTED = {
    "ClimbingUpOnShoulders",
    "FallingInHole",
    "RunningUpright",
    "StandingUpSword",
    "StrafingLeftSword",
    "StrafingRightSword",
    "TransitionCrouchingDown",
    "TransitionCrouchingUp",
    "TransitionUnequipBow",
    "TransitionWaitingHiddenWaitingUpright",
    "WalkingCrouched",
    "WalkingSword",
}


def balance(src, dst):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve():
        raise ValueError("Provide RobinTown.glb and a separate output")
    gpu = Renderer()

    def step(b, c, a, tr, orig):
        n = len(c.extras["frames"])
        if c.name in MOBILE:
            solve(gpu, b, c, a, tr, 18, mobile=True)
        elif c.name in LOCKED:
            solve(gpu, b, c, a, tr, 12, lock_ends=n > 2)
        elif c.name in UPPER:
            solve(
                gpu,
                b,
                c,
                a,
                tr,
                15,
                upper_only=True,
                lock_ends=n > 2 and c.name.startswith("Transition"),
            )
        elif c.name in PLANTED:
            solve(gpu, b, c, a, tr, 20, mobile=True, toe_weight=18000)
        # Match the individually evaluated clips before assembling the bank.
        for key, values in tr.items():
            if key[1] == "rotation" and not np.array_equal(values, orig[key]):
                tr[key] = validate(values, key[1], n, c.extras["loop"])

    try:
        refit(src, dst, only=MOBILE | LOCKED | UPPER | PLANTED, hook=step)
    finally:
        gpu.close()
    failures = rejected(src.stem, src, dst)
    hits = audit(dst)
    if failures or hits:
        raise ValueError((failures, hits))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    args = p.parse_args()
    balance(args.src, args.dst)

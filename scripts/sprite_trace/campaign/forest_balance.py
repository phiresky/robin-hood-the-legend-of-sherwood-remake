"""Fit forest Robin's native poses to all headings with separate foot and idle constraints."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from guard_bank import solve
from pixel_guard import rejected
from repair_cast import refit
from spatial_splat import Renderer

# Selected by native-view overlap, color and motion checks.
MOBILE = {
    "AimingWithBow",
    "BeingDead",
    "TransitionLoweringSword",
    "TransitionRaisingSword",
    "WaitingCape",
    "WaitingSword",
}
STANDARD = {
    "AimingWithBowUp",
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
    "ClimbingUpOnShoulders",
    "DyingBow",
    "DyingCrouched",
    "DyingSword",
    "DyingUpright",
    "ExtractingArrowCrouched",
    "ExtractingArrowUpright",
    "FallingBackBow",
    "FallingBackCrouched",
    "FallingBackSword",
    "FallingBackUpright",
    "HandlingTarget",
    "Hitting",
    "HittingTarget",
    "JumpingLongSword",
    "ParryingLeftSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "ParryingRightSmalltalk",
    "Paying",
    "Provoking",
    "Rolling",
    "Searching",
    "SearchingCrouched",
    "ShootingWithBow",
    "ShootingWithBowUp",
    "StandingUp",
    "StandingUpBow",
    "StandingUpSword",
    "StrafingLeftSword",
    "StrafingRightSword",
    "StrikingLowLeftSmalltalk",
    "StrikingLowRightSmalltalk",
    "StrikingStraightSword",
    "Taking",
    "TakingCrouched",
    "ThrowingPurse",
    "TransitionClimbingLadderUpWaitingCrouched",
    "TransitionClimbingWallDownWaitingUpright",
    "TransitionClimbingWallUpWaitingCrouched",
    "TransitionCrouchingDown",
    "TransitionEquipBow",
    "TransitionJumpingDownWaitingCrouched",
    "TransitionJumpingLongWaitingUpright",
    "TransitionJumpingUpWaitingCrouched",
    "TransitionLoadingBow",
    "TransitionLoweringBow",
    "TransitionParryingSwordWaitingSword",
    "TransitionRaisingBow",
    "TransitionRunningUprightWaitingUpright",
    "TransitionRunningUprightWalkingCrouched",
    "TransitionRunningUprightWalkingUpright",
    "TransitionUnloadBow",
    "TransitionWaitingCrouchedClimbingLadderDown",
    "TransitionWaitingCrouchedClimbingWallDown",
    "TransitionWaitingCrouchedJumpingDown",
    "TransitionWaitingCrouchedWalkingCrouched",
    "TransitionWaitingOnShouldersJumpingLong",
    "TransitionWaitingOnShouldersJumpingUp",
    "TransitionWaitingSwordJumpingLongSword",
    "TransitionWaitingSwordParryingSword",
    "TransitionWaitingUprightBoredWaitingUpright",
    "TransitionWaitingUprightJumpingUp",
    "TransitionWaitingUprightRunningUpright",
    "TransitionWaitingUprightWaitingUprightBored",
    "TransitionWaitingUprightWalkingUpright",
    "TransitionWalkingCrouchedRunningUpright",
    "TransitionWalkingCrouchedWaitingCrouched",
    "TransitionWalkingCrouchedWalkingUpright",
    "TransitionWalkingUprightRunningUpright",
    "TransitionWalkingUprightWaitingUpright",
    "Turning",
    "WaitingCrouched",
    "WaitingOnShoulders",
    "WaitingUprightBoredRandom",
    "WalkingBackwardsSword",
    "WalkingCrouched",
    "WalkingStairs",
    "WalkingSword",
    "WriggleUnderNet",
}
STRIDES = {
    "WalkingUpright",
    "RunningUpright",
    "WalkingCrouched",
    "WalkingSword",
    "WalkingBackwardsSword",
    "StrafingRightSword",
    "StrafingLeftSword",
    "WaitingUprightBored",
}


def anchor_idle(tr, orig):
    """Keep the original contact plane and both ends of the idle loop."""
    for key, v in tr.items():
        if key[0] == "Hips" or key[0].endswith(("Foot", "Leg", "ToeBase")):
            v[:] = orig[key]
        else:
            v[[0, -2, -1]] = orig[key][[0, -2, -1]]


def balance(src, dst):
    if src.name != "RobinHood.glb" or src.resolve() == dst.resolve():
        raise ValueError("Provide RobinHood.glb and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    gpu = Renderer()

    def step(b, c, a, tr, orig):
        if c.name in MOBILE:
            solve(gpu, b, c, a, tr, 20, mobile=True)
        elif c.name.startswith(("Walking", "Strafing")):
            solve(gpu, b, c, a, tr, 16, mobile=True, toe_weight=18000)
        else:
            lock = c.name.startswith("Transition") and len(c.extras["frames"]) >= 3
            solve(gpu, b, c, a, tr, 18, mobile=True, lock_ends=lock)

    def stride(b, c, a, tr, orig):
        if c.name == "WaitingUpright":
            # The standing pose sets ground level for every other clip.
            solve(gpu, b, c, a, tr, 20, upper_only=True, lock_ends=False)
            anchor_idle(tr, orig)
        else:
            solve(gpu, b, c, a, tr, 20, mobile=True, lock_ends=True, toe_weight=100000)

    try:
        with TemporaryDirectory() as work:
            base = Path(work) / src.name
            refit(src, base, only=MOBILE | STANDARD, hook=step)
            refit(base, dst, only=STRIDES | {"WaitingUpright"}, hook=stride)
    finally:
        gpu.close()
    failures = rejected(src.stem, src, dst)
    if failures:
        raise ValueError(failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    balance(args.src, args.dst)

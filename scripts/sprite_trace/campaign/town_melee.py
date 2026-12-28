"""Refine RobinTown's sword arcs, parry transitions and long jump."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import world_matrices
from town_climb import limit
from town_execution import grip
from town_jump import join_arm

PARRY = {"TransitionWaitingSwordParryingSword", "TransitionParryingSwordWaitingSword"}
JUMPS = {
    "TransitionWaitingSwordJumpingLongSword",
    "TransitionJumpingLongSwordWaitingSword",
}
TRACE = PARRY | {
    "ParryingSword",
    "StrikingLowRightSmalltalk",
    "StrikingRoundLeftSword",
    "StrikingSemiroundLeftSword",
}
LOCKED = {
    "BeingWeakSword",
    "ParryingLeftSmalltalk",
    "ParryingLowLeftSmalltalk",
    "ParryingLowRightSmalltalk",
    "ParryingLowSword",
    "StandingUpSword",
    "StrafingLeftSword",
    "StrikingLeftSmalltalk",
    "StrikingRightSmalltalk",
    "StrikingRoundRightSword",
    "StrikingStraightStrongSword",
}
ACTIONS = TRACE | LOCKED | JUMPS | {"JumpingLongSword"}


def anchor(a, tr):
    tr["Sword", "translation"][:-1] = world_matrices(a, tr)[
        :-1, a.names["RightGrasp"], :3, 3
    ]


def refine(src, dst):
    if src.name != "RobinTown.glb" or src.resolve() == dst.resolve():
        raise ValueError("Provide RobinTown.glb and a separate output")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as work:
        candidate = Path(work) / src.name
        gpu = Renderer()

        def step(b, c, a, tr, orig):
            locked = c.name in LOCKED
            solve(gpu, b, c, a, tr, 16 if locked else 29, mobile=True, lock_ends=locked)
            anchor(a, tr)

        try:
            refit(src, candidate, only=ACTIONS, hook=step)
        finally:
            gpu.close()
        actor, _ = subset(candidate, ("WaitingSword", "JumpingLongSword"))
        poses = {
            c.name: tracks_for(actor, c)
            for c in actor.a.animations
            if c.name in ("WaitingSword", "JumpingLongSword")
        }

        def join(b, c, a, tr, orig):
            if c.name in PARRY:
                limit(tr["LeftArm", "rotation"], 0, len(c.extras["frames"]) - 1, 1.50)
            if c.name in JUMPS:
                first = c.name.startswith("TransitionWaiting")
                name = "WaitingSword" if first else "JumpingLongSword"
                ref = poses[name]
                M = world_matrices(a, tr)[0]
                H = world_matrices(a, ref)[0]
                bound = (16.1, 16.3) if first else (9.5, 15.2)
                for side in ("Left", "Right"):
                    join_arm(
                        a,
                        tr,
                        ref,
                        0,
                        M,
                        H,
                        a.names["Hips"],
                        bound,
                        prop_scale(a, b),
                        side,
                    )
            if c.name in TRACE:
                grip(b, c, a, tr, False)
            anchor(a, tr)

        refit(candidate, dst, only=TRACE | JUMPS, hook=join)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    args = parser.parse_args()
    refine(args.src, args.dst)

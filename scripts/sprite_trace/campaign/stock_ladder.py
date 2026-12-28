"""Fit crossbow ladder transitions after stock_lean and before uniform_review."""

import argparse
from pathlib import Path

from scipy.spatial.transform import Rotation

from batches import height
from carryfit import subset
from guard_bank import solve
from halberd import prop_scale
from precision_feet import world
from reconstruct_bow import _crossbow
from repair_cast import refit, tracks_for
from spatial_splat import Renderer
from stock_playback import axes, correct, grasp

DESCENT = "TransitionWaitingCrouchedClimbingLadderDown"
LANDING = "TransitionClimbingLadderDownWaitingUprightAlerted"
# Frame count and idle sprite donor. The two-key alerted landing ends on
# an upright sprite even though the next action is the alert stance.
POSES = {
    DESCENT: (9, "WaitingUpright"),
    "TransitionWaitingUprightClimbingLadderDownAlerted": (9, "WaitingAlerted"),
    "TransitionClimbingLadderUpWaitingCrouched": (8, "WaitingUpright"),
    "TransitionClimbingLadderUpWaitingUprightAlerted": (8, "WaitingAlerted"),
    "TransitionWaitingUprightClimbingLadderUp": (2, "WaitingUpright"),
    "TransitionWaitingUprightClimbingLadderUpAlerted": (2, "WaitingAlerted"),
    "TransitionClimbingLadderDownWaitingUpright": (2, "WaitingUpright"),
    LANDING: (2, "WaitingUpright"),
}


def fit(bank, c, a, tr, orig, donors, gpu):
    def copy(dst, src, k):
        for key in tr:
            if key in donors[src]:
                tr[key][dst] = donors[src][key][k]

    n, idle = POSES[c.name]
    if n != len(c.extras["frames"]):
        raise ValueError(c.name)
    end = 0 if c.name.startswith("TransitionWaiting") else n - 1
    copy(end, idle, 0)
    # Seven identical ascending and descending images. The ninth frame
    # of the descent belongs to the climbing loop.
    if n == 8:
        for i in range(7):
            copy(i, DESCENT, 7 - i)
    solve(gpu, bank, c, a, tr, 24)
    px = prop_scale(a, bank)
    bind = a.transforms()
    size = height(bank) / px
    if n == 2:
        # Limit the thigh swing over the short step to the first rung.
        key = ("LeftUpLeg", "rotation")
        q = Rotation.from_quat(tr[key][:2])
        tr[key][1 - end] = (
            q[1 - end]
            * Rotation.from_rotvec((q[1 - end].inv() * q[end]).as_rotvec() * 0.13)
        ).as_quat()

    def move_hand(i, side, ref, amount):
        m = world(a, tr, i)
        h, r = a.names[side + "Hand"], a.names["Hips"]
        d = ((ref[h, :3, 3] - ref[r, :3, 3]) - (m[h, :3, 3] - m[r, :3, 3])) * px
        correct(a, tr, i, px, bind, size, m, side, d * amount)
        return d

    for i in range(n):
        ref = world(a, orig, i)
        if (n == 2 and i != end) or (n == 8 and i == 0):
            for side in ("Left", "Right"):
                move_hand(i, side, ref, 1)
        # Keep the trigger hand fixed in the stock's local coordinates.
        m = world(a, tr, i)
        target = grasp(a, ref, orig, i, px)[0]
        d = axes(tr, i) @ (grasp(a, m, tr, i, px)[0] - target)
        tr["Crossbow", "translation"][i] += d / px
    if c.name == LANDING:
        ref = world(a, donors["WaitingAlerted"], 0)
        d = move_hand(end, "Left", ref, 0.19)
        tr["Crossbow", "translation"][end] += d * 0.09 / px
    _crossbow(c.name, tr, n)


def run(src, out):
    dst = out / src.name
    if src.resolve() == dst.resolve() or src.stem != "Crossbowman00":
        raise ValueError("Use a native Crossbowman00 bank and a separate output")
    actor, _ = subset(src, ("WaitingAlerted", "WaitingUpright", DESCENT))
    donors = {c.name: tracks_for(actor, c) for c in actor.a.animations}
    gpu = Renderer()
    try:
        refit(src, dst, only=set(POSES), hook=lambda *args: fit(*args, donors, gpu))
    finally:
        gpu.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.src, args.out)

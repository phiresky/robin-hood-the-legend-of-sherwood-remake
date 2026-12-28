"""Resolve ambiguous blade orientations without changing shaft position or grips."""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from halberd_trace import field, pts, sample_loss
from repair_cast import refit
from repair_mounted import _dimensions

ACTIONS = {
    "ClimbingLadderUp",
    "ClimbingLadderDown",
    "ClimbingLadderUpAlerted",
    "ClimbingLadderDownAlerted",
    "BeingLiftedPeasantC",
    "BeingDroppedPeasantC",
    "BeingLiftedLittleJohn",
    "BeingDroppedLittleJohn",
    "TransitionWaitingSwordParryingSword",
    "TransitionParryingSwordWaitingSword",
}


def twist(m):
    """Signed change around local Y after removing the swing of the haft."""
    r = np.roll(m, 1, axis=0).transpose(0, 2, 1) @ m
    return np.rad2deg(np.arctan2(r[:, 0, 2] - r[:, 2, 0], r[:, 0, 0] + r[:, 2, 2]))


def path(cost, turn, choices, loop):
    """Find the cheapest sequence including the final turn back to frame zero."""
    delta = (
        turn[:, None, None] + choices[None, :] - choices[:, None] + 180
    ) % 360 - 180
    penalty = 0.08 * (delta / 45) ** 2
    # Keep a separate row for each initial state to close loops exactly.
    dp = np.diag(cost[0]) + np.where(np.eye(len(choices)), 0, np.inf)
    route = []
    for k in range(1, len(cost)):
        options = dp[:, :, None] + penalty[k]
        route.append(options.argmin(1))
        dp = options.min(1) + cost[k]
    if loop:
        dp += penalty[0].T
    i, j = np.unravel_index(dp.argmin(), dp.shape)
    result = [j]
    for pred in route[::-1]:
        result.append(pred[i, result[-1]])
    return result[::-1]


def fit(bank, c, a, tr, orig):
    n = len(c.extras["frames"])
    if not tr["Pole", "scale"][:n].any(1).all():
        raise ValueError(f"{c.name} needs a continuous visible pole")
    m = Rotation.from_quat(tr["Pole", "rotation"][:n]).as_matrix()
    px = _dimensions(a, bank)[2]
    choices = np.arange(-180, 180, 5)
    roll = Rotation.from_euler("y", choices[:, None], degrees=True).as_matrix()
    costs = []
    for k in range(n):
        pos = tr["Pole", "translation"][k] * px
        p = (pts * tr["Pole", "scale"][k]) @ (m[k] @ roll).transpose(0, 2, 1) + pos
        costs.append(sample_loss(field(bank, c.extras["actionId"], k), p))
    ix = path(np.array(costs), twist(m), choices, c.extras["loop"])
    tr["Pole", "rotation"][:n] = Rotation.from_matrix(m @ roll[ix]).as_quat()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / args.src.name
    if args.src.stem != "Guard A00" or args.src.resolve() == dest.resolve():
        p.error("Supply the fitted Guard A00 GLB and a separate output")
    refit(args.src, dest, only=ACTIONS, hook=fit)

"""Fit Guard A's raised and jumping parries after halberd_charge and the fine mesh pass."""

import argparse
from pathlib import Path

from arm_swivel import smooth
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import checked_fit
from precision_feet import place_boot
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions


def fit(src, dst, gpu):
    b = src.stem
    a, _ = subset(src, ("",))

    idle = "WaitingSword"
    enter = "TransitionWaitingSwordParryingSword"
    leave = "TransitionParryingSwordWaitingSword"
    low = "ParryingLowSword"
    hold = "ParryingSword"
    clips = {c.name: c for c in a.a.animations}
    px = _dimensions(a, b)[2]

    def seed(name):
        c = clips[name]
        n = len(c.extras["frames"])
        orig = tracks_for(a, c)
        tr = {key: v.copy() for key, v in orig.items()}

        # The left boot stays forward until the jumping low block.
        def plant():
            for k in range(n):
                for side, sign in (("Right", -1), ("Left", 1)):
                    back = (name == enter and k > 0) or (name == low and k < 5)
                    goal = [-5, 1, 0 if back else 4] if sign < 0 else [5, 1, 11]
                    direction = [sign * 2, -2, 5]
                    if name == low and k in (2, 3, 4):
                        if k == 2:
                            goal = [-9, 20, 4] if sign < 0 else [9, 22, 11]
                        else:
                            goal = [-8, 6, 3] if sign < 0 else [8, 14, 11]
                        direction = [sign, -4, 3.5]
                    place_boot(a, tr, k, side, goal, px, direction)

        plant()
        for count in (12, 12, 14):
            solve(gpu, b, c, a, tr, count)
            plant()
            for k in range(n):
                for key, track in tr.items():
                    if key[0] == "Pole":
                        track[k] = orig[key][k]
                for _ in range(5):
                    tighten(a, tr, k, px)
        return tr

    solved = {name: seed(name) for name in (idle, enter, low)}

    charge = tracks_for(a, clips["TransitionCharging"])
    threat = "TransitionWaitingSwordMenacing"
    ret = "TransitionMenacingWaitingSword"
    sheathe = "TransitionLoweringSword"

    def apply(bank, c, a, tr, orig):
        # Several transitions reuse the same charge, guard and parry frames.
        for key in tr:
            x, y, z = [solved[name][key] for name in (idle, enter, low)]
            if c.name == threat:
                tr[key][:3] = [x[0], charge[key][9], charge[key][7]]
            if c.name == ret:
                tr[key][:3] = [charge[key][7], charge[key][9], x[0]]
            if c.name == "Menacing":
                tr[key][0] = charge[key][7]
            if c.name == sheathe:
                tr[key][0] = orig[key][1]
            if c.name == idle:
                tr[key] = x
            if c.name == enter:
                tr[key][:3] = [x[0], y[1], z[0]]
            if c.name == leave:
                tr[key][:2] = [y[1], x[0]]
            if c.name == low:
                tr[key] = z.copy()
                tr[key][4] = z[3]
                tr[key][6] = x[0]
            if c.name == hold:
                tr[key][0] = z[0]
        if c.name in (enter, leave, low, threat, ret):
            smooth(a, tr, c)

    names = {idle, enter, leave, hold, low, threat, ret, "Menacing", sheathe}
    refit(src, dst, only=names, hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    checked_fit(args.src, args.out, args.root, fit)

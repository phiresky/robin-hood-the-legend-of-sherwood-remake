"""Fit Guard A combat footwork after halberd_parry.py."""

import argparse
from pathlib import Path

from arm_swivel import smooth
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import checked_fit
from pixel_guard import _snapshot
from precision_feet import place_boot
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions


def fit(src, dst, gpu):
    b = src.stem
    a, _ = subset(src, ("",))

    clips = {c.name: c for c in a.a.animations}
    idle = tracks_for(a, clips["WaitingSword"])
    charge = tracks_for(a, clips["TransitionCharging"])
    px = _dimensions(a, b)[2]
    _, spans, _, _, props, *_ = _snapshot(src, b)
    names = [
        n
        for n in clips
        if n.startswith(("Striking", "Parrying", "Executing", "Provoking"))
        and n
        not in ("ParryingSword", "ParryingLowSword", "StrikingStraightStrongSword")
    ]
    if len(names) != 18:
        raise ValueError("Unexpected halberd action set")

    def apply(bank, c, a, tr, orig):
        name = c.name
        n = len(c.extras["frames"])
        gaps = props["Pole"][1][spans[name]]

        # Dark boot positions across the sixteen headings distinguish the
        # two backswing steps from the planted short exchanges.
        def plant():
            for k in range(n):
                for side, sign in (("Right", -1), ("Left", 1)):
                    goal = [-5, 1, 4] if sign < 0 else [5, 1, 11]
                    direction = [sign * 2, -2, 5]
                    if (
                        name.endswith("RightSword")
                        and sign < 0
                        and 2 <= k < (7 if n == 8 else 8)
                    ):
                        goal = [-11, 1, -1]
                        direction = [-4, -2, 3]
                    if name.endswith("LeftSword") and sign > 0 and 3 <= k < 7:
                        goal = [5, 1, -3]
                        if k in (3, 6):
                            goal = [5, 1.4, -2]
                    if name.endswith("LeftSword") and sign > 0 and k in (2, 7):
                        goal = [5, 2.1, 8]
                        direction = [3, -2, 4]
                    if name == "ExecutingSword" and sign > 0 and k >= 3:
                        goal = [5, 3, 17] if k in (3, 6) else [5, 1, 23]
                    place_boot(a, tr, k, side, goal, px, direction)

        plant()
        for count in (8, 6):
            solve(gpu, b, c, a, tr, count)
            plant()
            for k in range(n):
                for key, track in tr.items():
                    if key[0] == "Pole":
                        track[k] = orig[key][k]
                sides = [s for s, g in zip(("Right", "Left"), gaps[k]) if g < 5]
                for _ in range(4):
                    tighten(a, tr, k, px, sides)
        # The first key matches the alert stance. Keep the separately fitted
        # right swing entry so the blade velocity remains continuous.
        for key, v in tr.items():
            if not name.endswith("RightSword"):
                v[0] = idle[key][0]
            if name in ("StrikingDownSword", "StrikingLowLeftSmalltalk"):
                j = n - 3
                v[j : j + 3] = charge[key][[7, 7, 9]]
        smooth(a, tr, c)

    refit(src, dst, only=set(names), hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    checked_fit(args.src, args.out, args.root, fit)

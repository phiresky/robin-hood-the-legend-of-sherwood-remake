"""Fit Guard combat footwork after halberd_parry.py."""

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


def spear_step(name, n, k, sign):
    # Both spear swings move the right boot. The halberd swing to
    # the left instead moves the left boot.
    goal = [-4, 1, 4] if sign < 0 else [4, 1, 11]
    direction = [sign * 2, -2, 5]
    if name.endswith("RightSword") and sign < 0 and 2 <= k < n - 1:
        if n == 9 and k == 5:
            goal = [-4, 2.7, 4]
        else:
            goal = [-10, 2.7 if k == 2 else 1.3, -5 if k < 6 else -2]
            direction = [-3, -2, 4]
    if name.endswith("LeftSword") and sign < 0 and 3 <= k < (7 if n == 8 else 5):
        goal = [-4, 1, -4 if k != 6 else -1]
    return goal, direction


def fit(src, dst, gpu):
    b = src.stem
    spear = b == "Guard B00"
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
        raise ValueError("Unexpected guard action set")
    if spear:
        names.remove("ExecutingSword")

    def apply(bank, c, a, tr, orig):
        name = c.name
        n = len(c.extras["frames"])
        gaps = props["Pole"][1][spans[name]]

        # Dark boot positions across the sixteen headings distinguish the
        # two backswing steps from the planted short exchanges.
        def plant():
            for k in range(n):
                for side, sign in (("Right", -1), ("Left", 1)):
                    if spear:
                        goal, direction = spear_step(name, n, k, sign)
                        place_boot(a, tr, k, side, goal, px, direction)
                        continue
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
        for count in (8, 7 if spear else 6):
            solve(gpu, b, c, a, tr, count)
            plant()
            for k in range(n):
                for key, track in tr.items():
                    if not spear and key[0] == "Pole":
                        track[k] = orig[key][k]
                sides = [s for s, g in zip(("Right", "Left"), gaps[k]) if g < 5]
                for _ in range(4):
                    tighten(a, tr, k, px, sides)
        # The first key matches the alert stance. Keep the separately fitted
        # right swing entry so the blade velocity remains continuous.
        for key, v in tr.items():
            if spear and name.startswith("Striking") and "Right" in name:
                if key[0] == "Pole":
                    v[0] = orig[key][0]
            elif not name.endswith("RightSword"):
                v[0] = idle[key][0]
            if name in ("StrikingDownSword", "StrikingLowLeftSmalltalk"):
                j = n - 3
                v[j : j + 3] = charge[key][[7, 7, 9]]
        if (
            spear
            and name.startswith("Striking")
            and ("Right" in name or name.endswith("LeftSword"))
        ):
            for _ in range(8):
                tighten(a, tr, 0, px)
            if name.endswith("RightSword") and n == 9:
                # Restore the measured spear reversal around the pivot.
                for k in (5, 6):
                    for key, v in tr.items():
                        if key[0] == "Pole":
                            v[k] = orig[key][k]
                    for _ in range(5):
                        tighten(a, tr, k, px)
        smooth(a, tr, c)

    refit(src, dst, only=set(names), hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    if args.src.stem not in ("Guard A00", "Guard B00"):
        p.error("Use Guard A00 or Guard B00")
    checked_fit(args.src, args.out, args.root, fit, bank=args.src.stem)

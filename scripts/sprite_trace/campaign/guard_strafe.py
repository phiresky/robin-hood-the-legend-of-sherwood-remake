"""Fit the mirrored side steps after combat, plus Guard B's stair stride."""

import argparse
from pathlib import Path

from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import checked_fit
from halberd_charge import STAIRS, stairs
from precision_feet import place_boot
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions

RIGHT = "StrafingRightSword"
LEFT = "StrafingLeftSword"


def fit(src, dst, gpu):
    b = src.stem
    a, _ = subset(src, (RIGHT, LEFT, "WaitingSword"))
    clips = {c.name: c for c in a.a.animations}
    if any(
        len(clips[name].extras["frames"]) != 6 or not clips[name].extras["loop"]
        for name in (LEFT, RIGHT)
    ):
        raise ValueError("Unexpected strafe cycle")
    px = _dimensions(a, b)[2]
    idle = tracks_for(a, clips["WaitingSword"])
    c = clips[RIGHT]
    tr = {key: v.copy() for key, v in tracks_for(a, c).items()}
    for key, v in tr.items():
        if key[0] != "Pole":
            v[:6] = idle[key][0]

    def plant():
        # The lead boot stays forward while the rear boot steps sideways.
        # Each support changes once per loop.
        for k in range(6):
            rear = [-10, -15, -12.3, -9.6, -6.9, -4.2][k]
            lead = [6, 9, 12, 9, 6, 4][k]
            place_boot(
                a, tr, k, "Right", [rear, 3 if k == 0 else 1, 3], px, [-3, -2, 4]
            )
            place_boot(
                a,
                tr,
                k,
                "Left",
                [lead, [1, 1, 1, 2.8, 4, 1][k], 11 if k != 4 else 9],
                px,
                [2, -2, 5],
            )

    plant()
    for _ in range(2):
        solve(gpu, b, c, a, tr, 12)
        plant()
        for k in range(6):
            for _step in range(4):
                tighten(a, tr, k, px)

    def apply(bank, c, a, t, orig):
        if c.name == STAIRS:
            stairs(gpu, c, a, t, orig, bank=bank)
            return
        # The source reuses every heading and anchor in reverse order.
        for key, v in t.items():
            v[:6] = tr[key][:6] if c.name == RIGHT else tr[key][:6][::-1]

    actions = {LEFT, RIGHT}
    if b == "Guard B00":
        actions.add(STAIRS)
    refit(src, dst, only=actions, hook=apply)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    if args.src.stem not in ("Guard A00", "Guard B00"):
        p.error("Use Guard A00 or Guard B00")
    checked_fit(args.src, args.out, args.root, fit, bank=args.src.stem)

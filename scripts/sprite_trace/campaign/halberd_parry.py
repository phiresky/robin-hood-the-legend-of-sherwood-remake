"""Fit parries after halberd_charge and the fine mesh pass for A, or guard_alert for B."""

import argparse
from pathlib import Path

import numpy as np

from arm_swivel import smooth
from carryfit import subset
from guard_bank import solve
from guard_parry import tighten
from halberd_bank import checked_fit
from halberd_charge import charge as fit_charge
from pixel_guard import _snapshot, charge_release, vault_takeoff
from precision_feet import place_boot, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions


def fit(src, dst, gpu):
    b = src.stem
    spear = b == "Guard B00"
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
                    if spear:
                        goal = [-4, 1, -1 if back else 4] if sign < 0 else [4, 1, 11]
                    direction = [sign * 2, -2, 5]
                    if name == low and k in (2, 3, 4):
                        if k == 2:
                            goal = [-9, 20, 4] if sign < 0 else [9, 22, 11]
                        else:
                            goal = [-8, 6, 3] if sign < 0 else [8, 14, 11]
                        if spear:
                            if k == 2:
                                goal = [-9, 23, 4] if sign < 0 else [8, 25, 11]
                            else:
                                goal = [-7, 6, 3] if sign < 0 else [7, 15, 11]
                        direction = [sign, -4, 3.5]
                    place_boot(a, tr, k, side, goal, px, direction)

        if spear and name == low:
            for k, y in ((2, 43), (3, 32), (4, 32)):
                hips = world(a, tr, k)[a.names["Hips"]]
                tr["Hips", "translation"][k, 1] += (
                    y / px - hips[1, 3]
                ) / np.linalg.norm(hips[:3, 1])
        plant()
        for count in (12, 12, 14):
            solve(gpu, b, c, a, tr, count)
            plant()
            for k in range(n):
                for key, track in tr.items():
                    if not spear and key[0] == "Pole":
                        track[k] = orig[key][k]
                for _ in range(5):
                    tighten(a, tr, k, px)
        return tr

    solved = {name: seed(name) for name in (idle, enter, low)}

    charge = tracks_for(a, clips["TransitionCharging"])
    if spear:
        original = charge
        charge = {key: v.copy() for key, v in original.items()}
        fit_charge(gpu, clips["TransitionCharging"], a, charge, original, bank=b)
    threat = "TransitionWaitingSwordMenacing"
    ret = "TransitionMenacingWaitingSword"
    sheathe = "TransitionLoweringSword"

    def apply(bank, c, a, tr, orig):
        # Several transitions reuse the same charge, guard and parry frames.
        for key in tr:
            x, y, z = [solved[name][key] for name in (idle, enter, low)]
            if c.name == "TransitionCharging":
                tr[key] = charge[key]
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
        if spear and c.name in (leave, enter):
            place_boot(a, tr, 0 if c.name == leave else 1, "Right", [-4, 1, 1], px)

    names = {
        idle,
        enter,
        leave,
        hold,
        low,
        threat,
        ret,
        "Menacing",
        "TransitionCharging" if spear else sheathe,
    }
    refit(src, dst, only=names, hook=apply)
    _, spans, _, _, props, _, hips = _snapshot(dst, b)
    family = b[:-2]
    pole = props["Pole"]
    if not vault_takeoff(hips[spans[low]], tuple(v[spans[low]] for v in pole), family):
        raise ValueError("Invalid jumping block")
    i = spans["TransitionCharging"]
    if not charge_release(pole[0][i], pole[1][i], family):
        raise ValueError("Invalid charging grip")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("../phase2"))
    args = p.parse_args()
    if args.src.stem not in ("Guard A00", "Guard B00"):
        p.error("Use Guard A00 or Guard B00")
    checked_fit(args.src, args.out, args.root, fit, bank=args.src.stem)

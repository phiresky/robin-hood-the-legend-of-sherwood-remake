"""Fit guard stride changes and hand exchanges before finger articulation."""

import numpy as np

from carryfit import subset
from guard_bank import solve
from guard_parry import rotate_towards, tighten
from guard_turn import SLOW, grip
from precision_feet import _place, place_boot, world
from repair_cast import refit, tracks_for
from repair_mounted import _dimensions, _hand

UPRIGHT = "TransitionRunningUprightWalkingUpright"


def decelerate(src, dest, gpu):
    spear = src.stem == "Guard B00"
    a, _ = subset(
        src,
        (
            "RunningUpright",
            "TransitionWaitingAlertedRunningAlerted",
            "TransitionRaisingSword",
            SLOW,
            "WaitingSword",
            "WalkingAlerted",
            "WalkingUpright",
            "FallingInHole",
        ),
    )
    donors = {c.name: tracks_for(a, c) for c in a.a.animations}

    def fit(bank, c, a, tr, orig):
        dims = _dimensions(a, bank)
        px = dims[2]

        def copy(dst, n, k, prop=True):
            for key in tr:
                if key[0] == "Pole" and not prop:
                    continue
                if key in donors[n]:
                    tr[key][dst] = donors[n][key][k]

        if c.name == "StandingUpSword":
            # The final pose is already in combat stance. Preserve hand order.
            copy(6, "WaitingSword", 0)
            solve(gpu, bank, c, a, tr, 18)
            for key in tr:
                tr[key][:6] = orig[key][:6]
            return

        # Both starts show the same stride. The trailing foot is still raised.
        copy(0, "RunningUpright", 4, False)
        for key in tr:
            if key[0] == "Pole":
                tr[key][0] = donors[SLOW][key][0]
        grip(a, tr, 0, dims, *((-14, 5) if spear else (7, -14)))

        def plant():
            place_boot(a, tr, 0, "Right", [-4, 1, 6], px, [-0.5, -3, 5])
            place_boot(a, tr, 0, "Left", [4, 5, -19], px, [1, -5, -1])
            if c.name == UPRIGHT:
                place_boot(a, tr, 1, "Right", [-5, 1, 13], px, None)
                place_boot(a, tr, 1, "Left", [4, 4, -15], px, None)

        if c.name == UPRIGHT:
            copy(1, "RunningUpright", 10, False)
            if spear:
                copy(2, "TransitionWaitingAlertedRunningAlerted", 1)
            else:
                copy(2, "FallingInHole", 4, False)
                grip(a, tr, 1, dims, 7, -14)
        else:
            copy(1, "TransitionWaitingAlertedRunningAlerted", 0)
            if spear:
                copy(2, "TransitionRaisingSword", 1)
            else:
                copy(2, "WalkingAlerted", 21)
                grip(a, tr, 1, dims, -9, 6)

        def release():
            # The left hand drops below the shaft as the axe swings forward.
            if not spear and c.name == SLOW:
                _hand(
                    a,
                    dims[0],
                    world(a, tr, 1),
                    dims[1],
                    tr,
                    1,
                    "Left",
                    np.array([-2, 21, 15]) / px,
                )

        release()
        plant()
        solve(gpu, bank, c, a, tr, 17)
        plant()
        solve(gpu, bank, c, a, tr, 7)
        for k in range(3):
            if spear:
                hands = (
                    ["Left", "Right"]
                    if k == 0 or (c.name == SLOW and k == 2)
                    else ["Left"]
                )
            else:
                free = 1 if c.name == SLOW else 2
                hands = ["Right"] if k == free else ["Right", "Left"]
            for _ in range(4):
                tighten(a, tr, k, px, hands)
        release()
        if c.name == UPRIGHT and spear:
            # Shorten the first step to join the loop and preserve the exit feet.
            place_boot(a, tr, 0, "Right", [-4, 3, -2], px, None)
            place_boot(a, tr, 0, "Left", [4, 4, -13], px, None)
            for key in tr:
                if key[0].endswith(("Foot", "Leg", "ToeBase")):
                    tr[key][2] = orig[key][2]

        elif c.name == UPRIGHT:
            join_stride(a, tr, donors, px)

    names = {UPRIGHT, SLOW}
    if not spear:
        names.add("StandingUpSword")
    refit(src, dest, only=names, hook=fit)


def join_stride(a, tr, donors, px):
    """Keep the feet and released hand within nine pixels of the adjoining cycles."""
    for k, n, j in [(0, "RunningUpright", -2), (2, "WalkingUpright", 0)]:
        m = world(a, tr, k)
        prev = world(a, donors[n], j)
        root = a.names["Hips"]
        for limb in ("LeftToeBase", "RightToeBase", "LeftHand"):
            i = a.names[limb]
            delta = (prev[i, :3, 3] - prev[root, :3, 3]) - (
                m[i, :3, 3] - m[root, :3, 3]
            )
            if np.linalg.norm(delta) * px > 9:
                delta *= 1 - 9 / (np.linalg.norm(delta) * px)
                if limb == "LeftHand":
                    q = m[i, :3, 3]
                    rotate_towards(
                        a, tr, k, m, "LeftArm", "LeftShoulder", q, q + delta, 1
                    )
                    continue
                for key, v in _place(a, m, limb, delta).items():
                    tr[key][k] = v

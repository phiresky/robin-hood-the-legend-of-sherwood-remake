"""Measure contact error and continuity in paired action samples (native pixels)."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from reconstruct_pair import (
    ABOUT,
    BALANCE,
    BOOST,
    CARRIERS,
    CLIMB,
    DESCEND,
    HOLD,
    JOHN,
    LANDMARKS,
    LET_GO,
    LOWER,
    QUARTER,
    RAISE,
    RIDE,
    SIDES,
    SMALLTALK,
    STRANGLE,
    VICTIM,
    WALK,
    WALK_BALANCE,
    WILL,
    _carrier_target,
    _closest,
    _range,
    _support,
    peer,
)


def measure(models):
    result = defaultdict(list)

    def gap(metric, a, b):
        result[metric].append(np.linalg.norm(a - b))

    def seam(a, b):
        for j in LANDMARKS:
            gap("carry seam", a[j], b[j])

    for key, bank in CARRIERS.items():
        lift, held, drop, walk = [
            peer(models, bank, name) for name in (RAISE, HOLD, LOWER, WALK)
        ]
        seam(lift[-1], held[0])
        seam(drop[0], held[0])
        for side in SIDES if bank == JOHN else ("Left",):
            for p in walk:
                gap("walking palm drift", p[side + "Palm"], held[0][side + "Palm"])
        for rider in ("Soldier A00", "Soldier B00", "RobinHood"):
            up, idle, down = [
                peer(models, rider, verb + key)
                for verb in ("BeingLifted", "BeingCarried", "BeingDropped")
            ]
            seam(up[-1], idle[0])
            seam(down[0], idle[0])
            gap("pelvis support", QUARTER @ idle[0]["Hips"], _support(bank, held[0]))
            for k, (p, q) in enumerate(zip(lift, up, strict=True)):
                for s, target in zip(SIDES, _carrier_target(bank, k, q)):
                    gap("carry palm", p[s + "Palm"], target)
    for rider in ("RobinHood", "RobinTown", WILL):
        up, idle, down = [peer(models, rider, a) for a in (CLIMB, RIDE, DESCEND)]
        for s, t in zip(SIDES, reversed(SIDES)):
            seat = peer(models, JOHN, BALANCE)[0][s + "Arm"] + [0, 4, 2]
            for p in idle:
                gap("foot on shoulder", seat, ABOUT @ p[t + "Foot"])
            for p in (up[-1], down[0]):
                gap("ankle seam", p[t + "Foot"], idle[0][t + "Foot"])
            for k in (1, 2, 3):
                helper = peer(models, JOHN, BOOST)[k]
                gap(
                    "climbing palm",
                    helper[s + "Arm"] + [0, 2, 2],
                    ABOUT @ up[k][t + "Palm"],
                )
    for side in SIDES:
        hand = side + "Palm"
        for a, k in ((BOOST, -1), (LET_GO, 0)):
            gap(
                "helper seam",
                peer(models, JOHN, a)[k][hand],
                peer(models, JOHN, BALANCE)[0][hand],
            )
        for p in peer(models, JOHN, WALK_BALANCE):
            gap("helper drift", p[hand], peer(models, JOHN, BALANCE)[0][hand])
    for other in ("Soldier A00", "Soldier B00"):
        for k in range(3, 11):
            p = peer(models, WILL, STRANGLE)[k]
            point = peer(models, other, VICTIM)[k - 2]["neck"] + [0, 0, 27]
            for side, dx in zip(SIDES, (3, -3)):
                gap("collar contact", p[side + "Palm"], point + [dx, 0, 2])
        for action in sorted(SMALLTALK):
            response = (
                action.replace("Striking", "Parrying")
                if action.startswith("Striking")
                else action.replace("Parrying", "Striking")
            )
            for k in (3, 4):
                first = peer(models, "RobinTown", action)[k]
                z = (_range("RobinTown") + _range(other)) / 2
                second = {
                    name: ABOUT @ v + [0, 0, z]
                    for name, v in peer(models, other, response)[k].items()
                }
                gap("blade distance", *_closest(first, second))
    return dict(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", type=Path, nargs="+")
    for root in parser.parse_args().models:
        print(root)
        for label, values in measure(root).items():
            print(
                f"{label:22s} n={len(values):4d} mean={np.mean(values):.3f} max={max(values):.3f}"
            )

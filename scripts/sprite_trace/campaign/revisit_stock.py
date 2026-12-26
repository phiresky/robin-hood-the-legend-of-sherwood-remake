"""Keep the crossbow in the right hand as the guard clears the ladder lip."""

import numpy as np

from repair_ranged import _arm, _put, basis
from revisit_ladder import DOWN, LADDER

# Descending order, fitted across the sixteen sprite views. Position in
# sprite pixels followed by the top and forward axes of the crossbow.
_STOCK = [
    (-1, 30, 8, 1, 10, 2, 6, -2, 8),
    (0, 23, 19, 3, 10, 0, 5, -2, 8),
    (0, 18, 22, 5, 9, 0, 4, -2, 9),
    (1, 15, 13, -3, 10, 0, 7, 2, 6),
    (-4, 10, 17, 5, 9, -1, 5, -2, 9),
    (-10, 6, 13, 4, 9, 1, 1, -1, 10),
    (-9, 5, 10, -1, 10, 0, -1, -1, 10),
    (-4, 2, 5, -2, 10, 1, 5, 0, 8),
    (-3, 45, 14, -8, 6, 1, 6, 7, 4),
]


def repair(bank, action, actor, tracks):
    if not bank.startswith("Crossbowman") or action not in LADDER:
        return
    bind = actor.transforms()
    n = len(tracks["Hips", "translation"]) - 1
    for k in range(n):
        step = k if LADDER[action] == DOWN else n - 1 - k
        row = np.array(_STOCK[step])
        axes = basis(row[3:6], row[6:])
        p = row[:3] / 32
        world = actor.transforms({a: v[k] for a, v in tracks.items()})
        offset = axes @ [0, -0.031, -0.125 if step == 8 else -0.057]
        p = _arm(actor, tracks, world, bind, 1.76, k, "Right", p + offset) - offset
        _put(tracks, k, "Crossbow", p, axes)
        if step == 0:
            _arm(
                actor,
                tracks,
                world,
                bind,
                1.76,
                k,
                "Left",
                p + axes @ [0, -0.031, 0.125],
            )

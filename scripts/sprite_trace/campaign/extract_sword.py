"""Keep the pole in the right hand while the left plucks out the arrow."""

import numpy as np

from batches import height
from refine_guards import hull, refine
from repair_guards import observations, set_arm
from revisit_ranged import legs

# Left hand targets in sprite units from the side and front views.
_FREE = [
    (9, 35, 10),
    (6, 31, 9),
    (0, 30, 9),
    (-6, 39, 7),
    (-10, 42, 10),
    (8, 49, 19),
    (9, 34, 14),
    (-9, 25, 17),
]


def repair(bank, clip, actor, tracks, original):
    ref = bank[:-2] + "00"
    rows = observations(ref, clip.name)
    bind = actor.transforms()
    h = np.ptp(actor.skin(bind)[:, 1])
    px = height(bank) / h
    proxy = dict(tracks)
    # Constrain only one wrist during the hull solve.
    for path in ("rotation", "translation"):
        proxy["Sword", path] = tracks["Pole", path].copy()
    for i, (center, axis, _, _) in enumerate(rows):
        if axis[2] < 0:
            axis = -axis
        hip = tracks["Hips", "translation"][i]
        hip[:] = np.array([-1, 28, 0]) * 100 / px
        world = actor.transforms({k: v[i] for k, v in tracks.items()})
        legs(
            actor, tracks, i, world, [([5, 5, 6], [1, 0, 3]), ([-5, 5, -4], [-1, 0, 3])]
        )
        grip = center - 7 * axis
        set_arm(actor, tracks, i, world, bind, h, "Right", grip / px)
        set_arm(actor, tracks, i, world, bind, h, "Left", np.array(_FREE[i]) / px)
        proxy["Sword", "translation"][i] = grip / px
        target = hull(ref, clip.name, i)
        if target is not None:
            refine(actor, proxy, i, px, target, True, False)
        wrist = proxy["Sword", "translation"][i]
        tracks["Pole", "translation"][i] = wrist + 2 * axis / px
        world = actor.transforms({k: v[i] for k, v in tracks.items()})
        goal = wrist + 16 * axis / px if i == 7 else np.array(_FREE[i]) / px
        set_arm(actor, tracks, i, world, bind, h, "Left", goal)


def select(bank, actions):
    names = (
        {"ExtractingArrowSword"} if bank.startswith(("Guard A", "Guard B")) else set()
    )
    return names & actions, repair, ()

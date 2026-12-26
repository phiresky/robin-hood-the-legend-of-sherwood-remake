"""Fit the carried shield across the waist and turn it side-on for the run."""

import numpy as np
from scipy.spatial.transform import Rotation

from refine_soldiers import world
from repair_mounted import _dimensions, _hand
from repair_soldiers import catalog

_IDS = {*range(13), 50, 51, *range(141, 152), 205, 233}

# Proportion of the pivot from front carry to the guard at his side,
# measured where the broad face of the shield turns edge-on. The return
# from alert finishes the pivot early, before the free hand gestures.
_PIVOT = {
    9: (0, 0.59),
    11: (0.81, 0.51, 0),
    12: (1, 1, 0.87, 0.7, 0.42, 0.13, 0),
    51: (0, 0.59),
    141: (0, 0.42, 0.69, 0.66, 1),
    142: (1, 0.9, 0.42, 0, 0, 0, 0, 0),
    233: (1, 0.9, 0.42, 0),
}


def select(bank, actions):
    choices = set()
    if bank.startswith("Soldier A"):
        choices = {
            a for a, info in catalog()[bank]["actions"].items() if info["id"] in _IDS
        }
    return actions & choices, repair, ()


def repair(bank, clip, actor, tracks, original):
    bind, h, px = _dimensions(actor, bank)
    n = len(clip.extras["frames"])
    key = catalog()[bank]["actions"][clip.name]["id"]
    pivot = _PIVOT.get(key)
    if pivot is not None and len(pivot) != n:
        raise ValueError(f"{bank}/{clip.name}: unexpected length")
    for i in range(n):
        w = pivot[i] if pivot is not None else float(key >= 143 or key == 10)
        m = world(actor, tracks, i)
        hip = m[actor.names["Hips"], :3, 3] * px
        left = m[actor.names["LeftArm"], :3, 3] * px
        center = hip + np.array([8 + 2.1 * w, 1.3 - 4.3 * w, 6.1 - 3.4 * w])
        center[2] += 0.35 * (left[2] - hip[2] - 1)
        q = Rotation.from_euler(
            "YXZ", [39 + 64 * w, -3 - 2 * w, 25 + 13 * w], degrees=True
        )
        grip = q.apply([0, 0.04, -0.055])
        palm = _hand(actor, bind, m, h, tracks, i, "Left", center / px + grip)
        tracks["Shield", "rotation"][i] = q.as_quat()
        tracks["Shield", "translation"][i] = palm - grip

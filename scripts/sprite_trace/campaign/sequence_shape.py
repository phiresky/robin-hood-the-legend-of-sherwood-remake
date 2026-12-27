"""Refine silhouettes in bind space without moving animated joints or props."""

from pathlib import Path
from shutil import copyfile

import numpy as np
from carryfit import subset
from shape_fit import store

BANKS = ("LadyMarian", "Stuteley", "Child", "ManCivilianOld", "MerryManBow")


def _smooth(t):
    s = np.clip(t, 0, 1)
    return s * s * (3 - 2 * s)


def _shape(bank, points):
    x, y, z = points.T
    out = points.copy()
    if bank == "LadyMarian":
        # A flared, trailing cloak in profile, with the front of the skirt
        # and the toe box at the same depth as the bind pose.
        back = _smooth((-z - 0.04) / 0.21)
        train = _smooth((0.83 - y) / 0.72)
        out[:, 2] -= back * (0.034 + 0.093 * train)
        out[:, 1] -= 0.033 * back * train * _smooth(y / 0.11)
        # Fill out the mantle around the shoulders, clear of the sleeves.
        mantle = (
            _smooth((y - 1.08) / 0.21)
            * _smooth((1.62 - y) / 0.16)
            * _smooth((0.33 - abs(x)) / 0.12)
        )
        out[:, 0] += x * 0.115 * mantle
        out[:, 2] += (z - 0.04) * 0.09 * mantle
    elif bank == "Stuteley":
        # The hair flares at the temples on either side of the bald crown.
        hair = (
            _smooth((y - 1.435) / 0.065)
            * _smooth((abs(x) - 0.055) / 0.06)
            * _smooth((z + 0.07) / 0.06)
        )
        out[:, 0] += x * 0.20 * hair
        # Bring the boots out around each leg while retaining the foot spacing.
        boots = _smooth((0.68 - y) / 0.22) * _smooth((abs(x) - 0.035) / 0.05)
        out[:, 0] += 0.16 * boots * (x - np.sign(x) * (0.196 - 0.13 * y))
        out[:, 2] += 0.13 * boots * (z + 0.028)
        tunic = (
            _smooth((y - 0.48) / 0.25)
            * _smooth((1.30 - y) / 0.2)
            * _smooth((0.34 - abs(x)) / 0.12)
        )
        out[:, 0] += x * 0.065 * tunic
        out[:, 2] += z * 0.1 * tunic
    elif bank in ("Child", "ManCivilianOld", "MerryManBow"):
        height = {"Child": 1.22, "ManCivilianOld": 1.66, "MerryManBow": 1.71}[bank]
        t = y / height
        # The lower legs taper too sharply in profile. Measure from each
        # shin's centreline and let the adjustment fade out above the knee.
        leg = _smooth((0.413 - t) / 0.125) * _smooth((abs(x) / height - 0.017) / 0.029)
        axis = height * (0.109 - 0.101 * t)
        out[:, 0] += 0.16 * leg * (x - np.sign(x) * axis)
        out[:, 2] += 0.19 * leg * (z + 0.019 * height)
        head = _smooth((t - 0.815) / 0.08)
        out[:, 0] += 0.07 * head * x
        out[:, 2] += 0.05 * head * z
    else:
        raise ValueError(bank)
    return out


def prepare(bank, model, candidate):
    """Apply once to the animated model, then rebake all rows for that bank."""
    source, target = Path(model), Path(candidate)
    if source.resolve() == target.resolve() or (
        target.exists() and source.samefile(target)
    ):
        raise ValueError("Use a separate output GLB")
    target.parent.mkdir(parents=True, exist_ok=True)
    if bank not in BANKS:
        return copyfile(source, target)
    actor, doc = subset(source, ())
    v = actor.v.astype(float)
    revised = _shape(bank, v)
    # The skin weights, tapers and offsets are calibrated for these particular
    # meshes. Refuse to detach weapon grips if the mesh layout changes.
    joints = actor.j[np.arange(len(v)), np.argmax(actor.w, axis=1)]
    hands = [i for i, n in enumerate(actor.ids) if actor.nodes[n].name.endswith("Hand")]
    if np.any((revised != v).any(1) & np.isin(joints, hands)):
        raise ValueError(f"{bank}: a hand vertex moved")
    # Use the same continuous deformation on both sides of UV seams. The
    # local derivative carries the normal and tangent basis into the new shape.
    step = 1e-5
    gradient = np.stack(
        [
            (_shape(bank, v + d) - _shape(bank, v - d)) / (2 * step)
            for d in np.eye(3) * step
        ],
        axis=2,
    )
    if np.min(np.linalg.det(gradient)) <= 0:
        raise ValueError("Non-invertible body transform")
    store(target, actor, doc, revised, gradient)
    return target

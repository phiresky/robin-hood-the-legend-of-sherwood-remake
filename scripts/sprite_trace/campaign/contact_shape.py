"""Refine hats, sleeves, boots and skirts at the existing bind height."""

from pathlib import Path
from shutil import copyfile

import numpy as np
from carryfit import subset
from sequence_shape import _smooth
from shape_fit import store

BANKS = ("RobinTown", "MerryManC", "MarianneWedding")


def _shape(bank, points):
    x, y, z = points.T
    out = points.copy()
    if bank in ("RobinTown", "MerryManC"):
        # Broader folded fabric at the shoulders. Taper before the neck and
        # the wrists so they retain the authored bow or sword contact.
        sleeve = _smooth(
            (y - (1.14 if bank == "MerryManC" else 1.10)) / 0.17
        ) * _smooth((1.56 - y) / 0.13)
        out[:, 0] += x * 0.084 * sleeve
        out[:, 2] += z * 0.155 * sleeve * _smooth((z + 0.205) / 0.12)
        if bank == "RobinTown":
            # The crown is narrower than the brim when viewed from behind.
            brim_y = 1.59
            brim = _smooth((y - brim_y + 0.067) / 0.062) * _smooth(
                (brim_y + 0.095 - y) / 0.075
            )
            out[:, 0] += 0.225 * x * brim
            out[:, 2] += 0.085 * (z - 0.025) * brim
        height = 1.79 if bank == "RobinTown" else 1.88
        t = y / height
        boots = _smooth(
            ((0.365 if bank == "MerryManC" else 0.39) - t) / 0.125
        ) * _smooth((abs(x) / height - 0.017) / 0.029)
        axis = height * (0.109 - 0.101 * t)
        out[:, 0] += 0.126 * boots * (x - np.sign(x) * axis)
        out[:, 2] += 0.145 * boots * (z + 0.019 * height)
    elif bank == "MarianneWedding":
        # Give the rear folds a longer train while maintaining the hem height.
        train = _smooth((0.84 - y) / 0.7) * _smooth((-z - 0.092) / 0.157)
        out[:, 2] -= 0.1 * train
        hem = _smooth((0.52 - y) / 0.33) * _smooth((abs(x) - 0.15) / 0.135)
        out[:, 0] += x * 0.045 * hem
        # Allow room beneath the veil at the back of the head and shoulders.
        veil = _smooth((y - 1.28) / 0.18) * _smooth((0.085 - z) / 0.11)
        out[:, 2] -= 0.025 * veil
        out[:, 0] += 0.082 * x * veil
    else:
        raise ValueError(bank)
    return out


def prepare(bank, src, dest):
    """Apply once after motion edits, then rebake all poses for the bank."""
    source, target = Path(src), Path(dest)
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
    joints = actor.j[np.arange(len(v)), np.argmax(actor.w, axis=1)]
    hands = [i for i, n in enumerate(actor.ids) if actor.nodes[n].name.endswith("Hand")]
    if np.any((revised != v).any(1) & np.isin(joints, hands)):
        raise ValueError(f"{bank}: a hand vertex moved")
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

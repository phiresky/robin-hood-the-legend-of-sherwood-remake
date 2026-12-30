"""Bow-local palm contacts during the forest actor's two-handed transfer."""

from functools import cache

import numpy as np
from scipy.interpolate import PchipInterpolator

HALF = 21.42
DEPTH = 8.19
EQUIP = "TransitionEquipBow"
STOW = "TransitionUnequipBow"
ORDER = {EQUIP: range(10), STOW: range(8, 0, -1)}
SIDES = ("Right", "Left")


def articulated(channels):
    """The transfer cancels the grip rotation at the root of each palm."""
    present = [(s + "Curl1", "translation") in channels for s in SIDES]
    if any(present) and not all(present):
        raise ValueError("Incomplete palm compensation")
    return all(present)


def held(side, phase):
    """The supporting hand stays closed while the other one changes position."""
    p = np.asarray(phase)
    if side == "Left":
        return ((p >= 2) & (p <= 4)) | (p >= 6)
    if side == "Right":
        return (p >= 4) & (p <= 6)
    raise ValueError(side)


@cache
def _curves():
    # The upper hand comes off the limb after the second catch. The new
    # downward path starts with a different velocity at that handoff.
    return (
        PchipInterpolator(np.arange(6), [17.65, 17.65, 17.65, 18.75, 16.3, 0.0]),
        PchipInterpolator([4.0, 4.11, 4.32, 5.0], [16.3, 15.1, 10.15, 0.0]),
        PchipInterpolator(
            [0.0, 3.45, 4.0, 5.0, 6.0, 6.35, 7.0, 9.0],
            [-13.0, -13.0, -7.2, 6.45, 8.52, 9.15, 10.8, 11.7],
        ),
    )


def station(side, phase):
    """Axial distance from the handle in undeformed sprite pixels."""
    p = np.asarray(phase)
    if not np.all(np.isfinite(p) & (p >= 0) & (p <= 9)):
        raise ValueError("Expected an equip phase from 0 through 9")
    lift, release, slide = _curves()
    if side == "Right":
        return slide(p)
    if side == "Left":
        return np.where(p < 4, lift(p.clip(0, 4)), release(p.clip(4, 5)))
    raise ValueError(side)


def point(side, phase):
    y = station(side, phase)
    return np.stack((np.zeros_like(y), y, -DEPTH * (y / HALF) ** 2), axis=-1)


def axis(side, phase):
    """Thumb direction follows the tangent. The first catch is underhand."""
    y = station(side, phase)
    tangent = np.stack(
        (np.zeros_like(y), np.ones_like(y), -2 * DEPTH * y / HALF**2), axis=-1
    )
    if side == "Left":
        tangent *= np.where(np.asarray(phase) < 4.8, -1.0, 1.0)[..., None]
    return tangent


def gap(side, phase, bow, hand, px):
    center = (
        bow[..., :3, 3] * px
        + (bow[..., :3, :3] @ point(side, phase)[..., None])[..., 0]
    )
    return np.linalg.norm(center - hand, axis=-1)


def contacts(world, names, phase, px):
    """Measure both palm markers independently, in right then left order."""
    phase = np.asarray(phase)
    if phase.shape != (len(world),):
        raise ValueError("Unexpected transfer timing")
    bow = world[:, names["Bow"]]
    if np.any(np.linalg.norm(bow[:, :3, :3], axis=1) < 1e-5):
        raise ValueError("Missing bow during transfer")
    active = np.column_stack([held(side, phase) for side in SIDES])
    gaps = np.empty(active.shape)
    for column, side in enumerate(SIDES):
        hand = world[:, names[side + "Hand"], :3, :3]
        curl = world[:, names[side + "Curl1"], :3, :3]
        closed = np.trace(np.linalg.solve(hand, curl), axis1=1, axis2=2) < 2.8
        # A partial curl can also register as closed during an approach.
        check = active[:, column] | (phase == np.rint(phase))
        if np.any(check & (closed != active[:, column])):
            raise ValueError(f"{side} hand released or closed at the wrong time")
        center = world[:, names[side + "Grasp"], :3, 3] * px
        gaps[:, column] = gap(side, phase, bow, center, px)
    return active, gaps

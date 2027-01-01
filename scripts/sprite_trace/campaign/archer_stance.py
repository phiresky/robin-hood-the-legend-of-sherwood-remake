"""Restore the two ready poses used after the Archer recovers.

The waiting loops use four drawings in each of two directions through
the same poses. At the belt the bow stays on the back. In the combat
stance the right hand grips the riser and the left holds the lower limb.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

import archer_forward as forward
from archer_restore_wood import DEPTH, TIP
from forest_fall import floor
from greatsword_falls import fit_grip
from skin import skin_rows
from stock_playback import world_matrices

UPRIGHT = "WaitingUpright"
BORED = "WaitingUprightBored"
READY = "WaitingSword"
CYCLE = [[6, 0, 0], [2, 0, 0], [2, 0, 0], [15, 0, 0], [4, 0, 0], [4, 0, 0]]
ACTIONS = {UPRIGHT: (3, CYCLE), BORED: (0, CYCLE), READY: (54, CYCLE)}
TWINS = {BORED: (0, UPRIGHT)}
STATIONS = (13.72, -3.31)
ORDER = [0, 1, 2, 3, 2, 1, 0]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def limb(station, px):
    """Match the depth and derivative of the arch, including its straight grip."""
    y = np.asarray(station, dtype=float)
    scale = forward.BOW[1] * px
    blend = np.clip((abs(y) / scale - 0.09) / 0.09, 0, 1)
    smooth = blend**2 * (3 - 2 * blend)
    derivative = 6 * blend * (1 - blend) * np.sign(y) / (0.09 * scale)
    coefficient = -DEPTH * forward.BOW[2] * px / (TIP * scale) ** 2
    z = coefficient * y**2 * smooth
    slope = coefficient * (2 * y * smooth + y**2 * derivative)
    return z, slope


def contact(bow, station, side, px, *, sliding=False):
    """Return a position in pixels and a tangent pointing toward the thumb."""
    basis = Rotation.from_quat(bow[:, 3:]).as_matrix()
    pole = basis[:, :, 1]
    normal = basis[:, :, 2]
    y = np.broadcast_to(station, (len(bow),))[:, None]
    z, slope = limb(y, px)
    if sliding:
        # The glove spans the change from the straight handle to the
        # curved limb. Use the chord between its two edges. The thumb
        # extends farther down the winding than the bent fingers do.
        lower = 1.87
        upper = 1.27 + 0.6 * np.clip((y - 5.8) / 2.3, 0, 1)
        slope = (limb(y + upper, px)[0] - limb(y - lower, px)[0]) / (lower + upper)
    center = bow[:, :3] + y * pole + z * normal
    axis = (pole + slope * normal) / np.hypot(slope, 1)
    return center, -axis if side == "Left" else axis


def pose(
    actor,
    first,
    px,
    skin,
    body,
    fingers,
    stations,
    holds,
    *,
    support=floor,
    transfer=None,
):
    """Refit both arms to the interpolated wood before finding the floor."""
    tracks = forward.body_tracks(actor, first, px, body, fingers)
    if transfer is not None:
        thumb, distance = transfer
        for joint in ("RightCurlThumb1", "RightCurlThumb2"):
            key = joint, "rotation"
            base = Rotation.from_quat(first[key][:1]).as_rotvec()
            tracks[key] = Rotation.from_rotvec(thumb[:, None] * base).as_quat()
    w = world_matrices(actor, tracks)
    if np.any(holds):
        for j, side in enumerate(("Left", "Right")):
            amount = holds[:, j]
            if np.any(amount):
                point, axis = contact(
                    body[:, -14:-7],
                    stations[:, j],
                    side,
                    px,
                    sliding=transfer is not None and side == "Left",
                )
                approach = (
                    distance if transfer is not None and side == "Right" else None
                )
                fit_grip(
                    actor, tracks, w, px, side, point, axis, amount, approach=approach
                )
        w = world_matrices(actor, tracks)
    return forward.place(tracks, px, body[:, :2], support(actor, w, px, skin))


def breathing(record, ticks):
    """Use the native intervals and a zero velocity at each change of direction."""
    body, fingers = forward.rows(record, 4)
    t = np.r_[0, np.cumsum([delay + 1 for delay, _, _ in CYCLE])]
    p = np.column_stack((body, fingers))
    # Add the last and first neighbors so the derivatives at both ends agree.
    motion = PchipInterpolator(
        np.r_[t[-2] - t[-1], t, t[-1] + t[1]],
        p[[ORDER[-2], *ORDER, ORDER[1]]],
        extrapolate=False,
    )
    sample = motion(ticks)
    return sample[:, :-2], sample[:, -2:]


def motions(actor, first, px, data):
    if set(data) != {UPRIGHT, READY}:
        raise ValueError("Expected the two Archer waiting poses")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    end = sum(delay + 1 for delay, _, _ in CYCLE)
    ticks = np.arange(4 * end + 1) / 4
    for name in (UPRIGHT, READY):
        body, fingers = breathing(data[name], ticks)
        ready = name == READY
        if ready and not np.all(fingers == 1):
            raise ValueError("Both Archer grips must remain closed at the ready")
        stations = np.broadcast_to(STATIONS, fingers.shape)
        holds = np.full(fingers.shape, float(ready))
        tracks = pose(actor, first, px, skin, body, fingers, stations, holds)
        paths[name] = ticks, tracks
    return paths


def build(src, dst):
    forward.apply(src, dst, ACTIONS, TWINS, motions, controls(), loops=tuple(ACTIONS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

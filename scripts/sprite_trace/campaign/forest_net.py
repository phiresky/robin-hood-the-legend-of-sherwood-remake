"""Fit forest Robin's struggle and settle back into the held first pose.

The second and fourth sprites agree in all sixteen directions. Use one
path from a raised left knee through the middle pose to a raised right
knee. Traverse it in both directions on the four different frame waits.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

import forest_fall as fall
from skin import skin_rows

STRUGGLE = "WriggleUnderNet"
ACTIONS = {STRUGGLE: (133, [[2, 0, 0], [6, 0, 0], [2, 0, 0], [3, 0, 0]])}
END = 17


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def path(data):
    steps = data["steps"]
    if not isinstance(steps, int) or steps < 1:
        raise ValueError("Expected a positive number of controls per step")
    u = np.arange(6 * steps + 1) / steps
    values = fall.rows(data, len(u))
    if np.any(values[:, :2]):
        raise ValueError("The struggle must stay in place")
    pose = CubicSpline(u, values, bc_type="natural", extrapolate=False)
    # The long second frame pauses near the middle of the struggle.
    # Flat neighbors keep both ends stationary for the frozen wait.
    phase = PchipInterpolator(
        [-1, 0, 3, 7, 10, 13, END, END + 1],
        [0, 0, 3, 3.55, 6, 3, 0, 0],
        extrapolate=False,
    )
    return lambda ticks: pose(phase(ticks))


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    t, tr = fall.sample(actor, first, px, skin, path(data[STRUGGLE]), END)
    return {STRUGGLE: (t, tr)}


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls(), hold=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

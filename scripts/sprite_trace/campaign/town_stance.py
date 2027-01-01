"""Fit RobinTown's idle turn while keeping the bow and sword on the body."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from skin import skin_rows
from town_pose import apply, controls, place, tracks

IDLE = "WaitingUpright"
DELAYS = [5, 2, 2, 15, 2, 1, 1, 1, 2, 15, 2, 2]
ACTIONS = {IDLE: (3, [[v, 0, 0] for v in DELAYS])}
CLOCK = np.cumsum([0, *(v + 1 for v in DELAYS)])
# The return sweep uses identical drawings in every view.
PHASE = [3, 2, 1, 0, 1, 2, 3, 4, 5, 6, 5, 4, 3]


def poses(ticks):
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    rows = controls(data, 7)
    # The long glances last sixteen ticks each. Preserve the pause and
    # allow three ticks to turn toward the following drawing.
    holds = [CLOCK[4] - 3, CLOCK[10] - 3]
    x = np.insert(CLOCK, [4, 10], holds)
    y = np.insert(PHASE, [4, 10], [0, 6])
    phase = PchipInterpolator(
        np.r_[x[-2] - x[-1], x, x[-1] + x[1]], np.r_[y[-2], y, y[1]]
    )
    return PchipInterpolator(np.arange(7), rows)(phase(ticks))


def motions(actor, first, px):
    ticks = np.arange(CLOCK[-1] + 1)
    row = poses(ticks)
    tr = tracks(actor, first, px, row)
    skin = skin_rows(actor, np.arange(len(actor.v)))
    return {IDLE: (ticks, place(actor, tr, px, skin, row[:, :2]))}


def build(src, dst):
    apply(src, dst, ACTIONS, motions, loops=(IDLE,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

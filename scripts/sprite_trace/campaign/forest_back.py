"""Fit forest Robin falling backward with the bow and staff on his back.

The standing and crouched falls use different launches but agree at the
last three poses. The unconscious action holds the bent knees. The second
resting action has a straighter stance, open hand and turned head.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline

import forest_fall as fall
from skin import skin_rows

UPRIGHT = "FallingBackUpright"
CROUCHED = "FallingBackCrouched"
REST = "BeingUnconscious"
DEAD = "BeingDeadFallenBack"
TAIL = [[1, 7, 0], [1, 7, 0], [1, 7, 0], [2, 2, 0], [1, 0, 0]]
ACTIONS = {
    UPRIGHT: (44, [[3, 0, 0], [1, 7, 0], *TAIL]),
    CROUCHED: (46, [[1, 1, 0], [1, 4, 0], *TAIL]),
    REST: (48, [[1, 0, 0]]),
    DEAD: (45, [[1, 0, 0]]),
}
END = 15
JOIN = 10
PREFIX = 8


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def curves(data):
    upright = fall.curve(data[UPRIGHT], END)
    ticks = np.arange(PREFIX * 2 + 1) / 2
    poses = fall.rows(data[CROUCHED], len(ticks) - 1)
    # The right knee is already leaving the ground in the first pose.
    velocity = 2 * (poses[1] - poses[0])
    velocity[-2:] = 0
    crouched = CubicSpline(
        ticks,
        np.vstack((poses, upright(JOIN))),
        bc_type=((1, velocity), (1, upright(JOIN, 1))),
        extrapolate=False,
    )
    return upright, crouched


def resting(actor, first, px, skin, pose, *, external_staff=False, bow_grip=None):
    row = fall.rows(pose, 1, external_staff=external_staff)
    tr, travel, w = fall.pose(actor, first, px, row, bow_grip=bow_grip)
    fall.register(tr, fall.floor(actor, w, px, skin), px, travel=travel)
    return np.zeros(1), tr


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    pair = fall.joined(actor, first, px, skin, *curves(data), JOIN)
    dead = resting(actor, first, px, skin, data[DEAD])
    return dict(zip((UPRIGHT, CROUCHED, REST, DEAD), (*pair, dead), strict=True))


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

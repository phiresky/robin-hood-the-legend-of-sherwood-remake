"""Robin holds his staff through the armed backward fall and both rests.

The clock uses the shared sword action names. The forest costume carries a
quarterstaff in those slots. Its center stays in the right palm, including
the part of the fall where the hand passes above the head.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_back as back
import forest_fall as fall
from leg_posture import orientation
from skin import skin_rows
from stock_playback import world_matrices

FALL = "FallingBackSword"
REST = "BeingUnconsciousSword"
DEAD = "BeingDeadFallenBackSword"
ACTIONS = {
    FALL: (107, back.ACTIONS[back.UPRIGHT][1]),
    REST: (108, [[1, 0, 0]]),
    DEAD: (109, [[1, 0, 0]]),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def grip(actor, first, tracks, *, offset=None):
    """Carry the guard's wrist-to-shaft rotation through the grounded poses."""
    ref = world_matrices(actor, {k: v[:1] for k, v in first.items()})[0]
    hand = actor.names["RightHand"]
    local = orientation(ref[hand]).T @ orientation(ref[actor.names["Staff"]])
    w = world_matrices(actor, tracks)
    rot = orientation(w[:, hand]) @ local
    tracks["Staff", "rotation"] = Rotation.from_matrix(rot).as_quat()
    tracks["Staff", "translation"] = w[:, actor.names["RightGrasp"], :3, 3].copy()
    if offset is not None:
        # Signed distance from the center to the palm in model units.
        tracks["Staff", "translation"] -= np.asarray(offset)[:, None] * rot[:, :, 1]


def motions(actor, first, px, data):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    path = fall.curve(data[FALL], back.END, external_staff=True)
    t, tr = fall.sample(actor, first, px, skin, path, back.END)
    grip(actor, first, tr)
    resting = {k: v[-1:] for k, v in tr.items()}
    dead = back.resting(actor, first, px, skin, data[DEAD], external_staff=True)
    grip(actor, first, dead[1])
    return {FALL: (t, tr), REST: (np.zeros(1), resting), DEAD: dead}


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

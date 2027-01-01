"""Keep the bow in Robin's left hand through the backward fall and rests.

The staff stays strapped to the back. During the turn the lower bow tip
passes the shin and the upper tip swings past the staff. Follow the left
hand through both clearances and reconstruct a taut string at each key.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_back as back
import forest_fall as fall
from forest_load import LOAD
from forest_transfer import rig_bow
from leg_posture import orientation
from skin import skin_rows
from stock_playback import world_matrices

FALL = "FallingBackBow"
REST = "BeingUnconsciousBow"
DEAD = "BeingDeadFallenBackBow"
ACTIONS = {
    # The bow action holds the final image for only one tick.
    FALL: (114, [*back.ACTIONS[back.UPRIGHT][1][:-1], [0, 0, 0]]),
    REST: (115, [[1, 0, 0]]),
    DEAD: (116, [[1, 0, 0]]),
}
STEPS = 8


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def bow_grip(actor, ready):
    """Use the fingers, contact and local handle axis of the loading pose."""
    frame = {key: value[:1] for key, value in ready.items()}
    w = world_matrices(actor, frame)[0]
    hand = actor.names["LeftHand"]
    bow = w[actor.names["Bow"]]
    local = orientation(w[hand]).T @ orientation(bow)
    scale = np.linalg.norm(bow[:3, :3], axis=0)
    fingers = {
        key: v
        for key, v in frame.items()
        if key[0].startswith("LeftCurl") or key[0] == "LeftGrasp"
    }
    if ("LeftGrasp", "translation") not in fingers or (
        "LeftCurl1",
        "rotation",
    ) not in fingers:
        raise ValueError("Expected the articulated bow grip")

    def place(actor, tr, px, roll):
        count = len(roll)
        for key, v in fingers.items():
            tr[key] = np.repeat(v, count, axis=0)
        world = world_matrices(actor, tr)
        palm = orientation(world[:, hand])
        turn = Rotation.from_euler("y", roll[:, None], degrees=True).as_matrix()
        rotation = Rotation.from_matrix(palm @ local @ turn)
        center = world[:, actor.names["LeftGrasp"], :3, 3] * px
        rig_bow(
            tr, px, center, rotation, np.tile(scale, (count, 1)), np.zeros_like(center)
        )
        for node in ("Top string", "Bottom string"):
            tr[node, "scale"][:, [0, 2]] *= 0.45
        return world

    return place


def motions(actor, first, px, data, ready):
    skin = skin_rows(actor, np.arange(len(actor.v)))
    path = fall.curve(data[FALL], back.END, steps=STEPS)
    grip = bow_grip(actor, ready)
    # The long lever magnifies interpolation errors during the quick turn.
    extra = np.arange(3 * 24 + 1, 7 * 24, 2) / 24
    t, tr = fall.sample(
        actor, first, px, skin, path, back.END, bow_grip=grip, extra_ticks=extra
    )
    resting = {key: v[-1:] for key, v in tr.items()}
    dead = back.resting(actor, first, px, skin, data[DEAD], bow_grip=grip)
    return {FALL: (t, tr), REST: (np.zeros(1), resting), DEAD: dead}


def build(src, bank, dst):
    fall.append_falls(src, bank, dst, ACTIONS, motions, controls(), references=(LOAD,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Fit the Archer's backward falls, unconscious holds and separate fatal poses.

The carried bow can support the back during a landing. The two armed
actions share their exact sprite frames, despite their different names.
"""

import argparse
import json
from pathlib import Path

import numpy as np

import archer_forward as forward
from forest_back import ACTIONS as BACK_ACTIONS
from forest_back import END
from forest_fall import floor
from skin import skin_rows

UPRIGHT = "FallingBackUpright"
REST = "BeingUnconscious"
DEAD = "BeingDeadFallenBack"
ARMED = "FallingBackSword"
HELD = "BeingUnconsciousSword"
FLAT = "BeingDeadFallenBackSword"
FALL = BACK_ACTIONS[UPRIGHT][1]
STILL = BACK_ACTIONS[REST][1]
TWINS = {
    "FallingBackBow": (114, ARMED),
    "BeingUnconsciousBow": (115, HELD),
    "BeingDeadFallenBackBow": (116, FLAT),
}
ACTIONS = {
    UPRIGHT: (44, FALL),
    REST: (48, STILL),
    DEAD: (45, STILL),
    ARMED: (107, FALL),
    HELD: (108, STILL),
    FLAT: (109, STILL),
    "FallingBackBow": (114, FALL),
    "BeingUnconsciousBow": (115, STILL),
    "BeingDeadFallenBackBow": (116, STILL),
}
GRIP = 1.06


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def support(actor, world, px, skin):
    """Use the lowest vertex of the skin, the bow or the quiver."""
    height = floor(actor, world, px, skin)
    for name in ("Bow", "Quiver"):
        node = actor.names[name]
        obj = actor.a.meshes[actor.nodes[node].mesh]
        row = world[:, node, 1]
        for prim in obj.primitives:
            positions = actor.get(prim.attributes.POSITION)
            lowest = (row[:, :3] @ positions.T).min(axis=1) + row[:, 3]
            height = np.minimum(height, lowest * px)
    return height


def motions(actor, first, px, data):
    if set(data) != {UPRIGHT, ARMED, DEAD, FLAT}:
        raise ValueError("Expected the two Archer falls and two separate fatal poses")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    for name, hold, flat in ((UPRIGHT, REST, DEAD), (ARMED, HELD, FLAT)):
        held = name == ARMED
        paths[name], paths[hold] = forward.fall(
            actor, first, px, skin, data[name], held, END, grip=GRIP, support=support
        )
        body, fingers = forward.rows(data[flat], 1)
        if held and fingers[0, 0] != 1.0:
            raise ValueError("The grip must remain closed in the fatal pose")
        paths[flat] = (
            np.zeros(1),
            forward.pose(
                actor, first, px, skin, body, fingers, held, grip=GRIP, support=support
            ),
        )
    return paths


def build(src, dst):
    forward.apply(src, dst, ACTIONS, TWINS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Join Robin's parries to the staff guard and land the low parry on both feet."""

import argparse
import json
from pathlib import Path

import numpy as np

import forest_guard as guard
import forest_stage
from forest_draw import pack

ENTER = "TransitionWaitingSwordParryingSword"
LEAVE = "TransitionParryingSwordWaitingSword"
HIGH = "ParryingSword"
LOW = "ParryingLowSword"
BLOCK = 32
LAND = 226
TUCK = 110
FLIGHT = 16
COUNT = LAND - 1 - FLIGHT
ORDER = {
    ENTER: (0, 16, BLOCK, BLOCK),
    LEAVE: (BLOCK, 16, 0, 0),
    HIGH: (BLOCK, BLOCK),
    LOW: (BLOCK, 56, 84, TUCK, TUCK + FLIGHT, 150, LAND, LAND),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def coast(tracks, travel, duration):
    """Keep the repeated tuck while moving through the top of the jump."""
    u = np.arange(1, FLIGHT + 1) / FLIGHT
    step = np.outer(u, travel)
    if (
        step.shape != (FLIGHT, 3)
        or not np.isfinite(duration)
        or duration <= 0
        or not np.isfinite(step).all()
    ):
        raise ValueError("The parry needs a 3D displacement and positive flight time")
    step[:, 1] += 0.5 * 9.81 * duration**2 * u * (1 - u)
    # Use one binary grid for the marker, loose equipment and hip root.
    # It survives float32 storage in both metres and rig centimetres.
    step = np.rint(step * 2**18) / 2**18
    world = {"SpriteOrigin", "Staff", "Bow", "Top string", "Bottom string"}
    for (node, kind), values in tracks.items():
        pose = values[TUCK]
        k = TUCK + 1
        arc = np.tile(pose, (FLIGHT, 1))
        if kind == "translation" and (node in world or node == "Hips"):
            arc = pose.astype("<f4") + step * (100 if node == "Hips" else 1)
        tracks[node, kind] = np.vstack([values[:k], arc, values[k:]])


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ORDER)
    # Low parry lands on the second breathing pose of the combat idle.
    data = controls()
    tracks = guard.from_guard(actor, clips, data, COUNT, tail=(1,))
    native = actions[LOW][1]
    coast(tracks, data["travel"], float(native[4] - native[3]))
    binary = bytearray(actor.data)
    for name, order in ORDER.items():
        path = guard.intervals(order)
        # Preserve the flight arc across the two identical airborne sprites.
        times, values = guard.paced(
            actor, tracks, path, actions[name][1], uniform=name == LOW
        )
        keys = guard.sequence(path)
        copied = (keys == 0) | (keys == LAND)
        forest_stage.append(
            doc, binary, name, actions[name], times, values, copied=copied
        )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

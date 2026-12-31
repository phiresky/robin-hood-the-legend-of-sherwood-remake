"""Beckon with Robin's left hand while his right hand plants the staff."""

import argparse
import json
from pathlib import Path

import numpy as np

import forest_guard as guard
import forest_stage
from forest_draw import pack

TAUNT = "Provoking"
# Start in guard, release the shaft, extend a palm and draw the fingers
# towards the face. The return visits the same poses with shorter waits.
CURL = 56
ORDER = {TAUNT: (0, 24, 40, CURL, 40, 24, 0, 0)}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ORDER)
    data = controls()
    tracks = guard.from_guard(actor, clips, data, CURL)
    source = actions[TAUNT]
    path = guard.intervals(ORDER[TAUNT])
    finger = 0.1 * np.r_[1.0, np.asarray(data["Left"])[:, 1]]
    times, values = guard.paced(actor, tracks, path, source[1], finger=finger)
    binary = bytearray(actor.data)
    forest_stage.append(
        doc,
        binary,
        TAUNT,
        source,
        times,
        values,
        copied=np.array([0, len(times) - 2, len(times) - 1]),
    )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

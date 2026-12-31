"""Build the two lateral staff strikes from their six measured poses."""

import argparse
import json
from pathlib import Path

import numpy as np

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_exchange import join
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from halberd import prop_scale

ACTIONS = {"StrikingRightSword": 69, "StrikingLeftSword": 70}
TICKS = np.array([0, 1, 3, 6, 8, 10, 13])
ORDER = [0, 1, 2, 3, 4, 5, 0]
STEPS = 16


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    if (
        extra["actionId"] != ACTIONS[name]
        or extra["actionDone"] != 3
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    ):
        raise ValueError(f"Unexpected lateral strike clock or cue for {name}")


def motion(stance, data):
    # The first windup lasts just 40 ms. Sample the knee turn more densely
    # to keep the forward boot planted during linear playback.
    ticks = np.r_[
        np.arange(2 * STEPS) / (2 * STEPS),
        np.arange(STEPS, TICKS[-1] * STEPS + 1) / STEPS,
    ]
    tr = stance.motion(data, ORDER, ticks, movement=TICKS, settle=True)
    # Finish the shin twist before the loaded heel leaves the guard.
    join(stance, tr, ticks, width=0.75)
    combat.roll_with_hands(stance.actor, tr)
    for key, values in tr.items():
        values[[0, -1]] = stance.first[key][0]
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ACTIONS)
    _, first, _ = read_tracks(actor, clips[GUARD])
    stance = combat.Stance(actor, first, prop_scale(actor, "RobinHood"))
    data = controls()
    if data.keys() != ACTIONS.keys():
        raise ValueError("Unexpected set of lateral strikes")
    binary = bytearray(actor.data)
    for name in ACTIONS:
        check_clock(name, actions[name][0])
        times, tr = motion(stance, data[name])
        forest_stage.append(doc, binary, name, actions[name], times, tr, copied=[0, -1])
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

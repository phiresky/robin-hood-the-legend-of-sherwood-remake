"""Add Robin's straight staff strike, recoil and exhaustion on their game clocks."""

import argparse
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_exchange import join
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from halberd import prop_scale


class Sequence(NamedTuple):
    action: int
    done: int
    ticks: np.ndarray
    order: list[int]


# Pose zero is the two-handed guard. Exhaustion starts and ends with the
# shaft already lowered. The game can hold that pose during recovery.
ACTIONS = {
    "StrikingStraightSword": Sequence(
        67, 4, np.array([0, 2, 4, 6, 9, 13, 15]), [0, 1, 2, 3, 3, 2, 0]
    ),
    "BeingWeakSword": Sequence(
        101,
        8,
        np.array([0, 2, 6, 9, 13, 18, 22, 25, 29, 32]),
        [1, 2, 3, 4, 5, 4, 3, 2, 1, 1],
    ),
    "BeingHitSword": Sequence(102, 3, np.array([0, 1, 3, 6, 8]), [0, 1, 2, 1, 0]),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    seq = ACTIONS[name]
    if (
        extra["actionId"] != seq.action
        or extra["actionDone"] != seq.done
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(seq.ticks)]
    ):
        raise ValueError(f"Unexpected staff action clock or event for {name}")


def motion(stance, seq, data):
    ticks = np.arange(seq.ticks[-1] * combat.STEPS + 1) / combat.STEPS
    tr = stance.motion(data, seq.order, ticks, settle=True, movement=seq.ticks)
    if seq.order[0] == 0:
        join(stance, tr, ticks, width=min(seq.ticks[1], seq.ticks[-1] - seq.ticks[-2]))
    # Reuse the exact transforms at repeated frames, including the two
    # returns through the shaft slide and the held exhaustion pose.
    for key, values in tr.items():
        poses = {0: stance.first[key][0]}
        for index, pose in zip(seq.ticks * combat.STEPS, seq.order, strict=True):
            values[index] = poses.setdefault(pose, values[index])
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ACTIONS)
    _, first, _ = read_tracks(actor, clips[GUARD])
    stance = combat.Stance(actor, first, prop_scale(actor, "RobinHood"))
    data = controls()
    if data.keys() != ACTIONS.keys():
        raise ValueError("Unexpected set of staff strike and reaction controls")
    binary = bytearray(actor.data)
    for name, seq in ACTIONS.items():
        check_clock(name, actions[name][0])
        times, tr = motion(stance, seq, data[name])
        guards = seq.ticks[np.array(seq.order) == 0] * combat.STEPS
        forest_stage.append(doc, binary, name, actions[name], times, tr, copied=guards)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

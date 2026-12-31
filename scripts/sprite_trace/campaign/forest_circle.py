"""Create Robin's full and half circular staff strikes in local space."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_exchange import join
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_combat import blend
from john_gait import SIDES

ACTIONS = {
    "StrikingRoundRightSword": 71,
    "StrikingRoundLeftSword": 72,
    "StrikingSemiroundRightSword": 73,
    "StrikingSemiroundLeftSword": 74,
}
PAIRS = {
    "StrikingSemiroundRightSword": "StrikingRoundRightSword",
    "StrikingSemiroundLeftSword": "StrikingRoundLeftSword",
}
TICKS = np.array([0, 1, 3, 5, 7, 9, 11, 13, 16, 18, 20])
ORDER = [*range(10), 0]
STEPS = 16


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    frames = [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    frames[3][2] = 194
    if (
        extra["actionId"] != ACTIONS[name]
        or extra["actionDone"] != 5
        or extra["loop"]
        or extra["frames"] != frames
    ):
        raise ValueError(f"Unexpected circular strike clock or cue for {name}")


def foot_path(stance, data, side, ticks):
    """Turn about a point in the sole, then add stride and ground clearance."""
    rows = data["feet"][side]
    path = combat.checked(rows, (len(rows), 5))
    if (
        len(rows) < 2
        or path[0, 0] != 0
        or path[-1, 0] != TICKS[-1]
        or not np.all(np.diff(path[:, 0]) > 0)
        or np.any(path[[0, -1], 1:] != 0)
        or np.any(path[:, 3] < 0)
        or np.any((path[:, 1] < 0) | (path[:, 1] > 47))
        or (side == "Right" and np.any(path[:, [1, 3, 4]] != 0))
    ):
        raise ValueError(f"Invalid {side} boot path")
    pitch, yaw, lift, advance = blend(path[:, 0], path[:, 1:], 0, ticks).T
    pitch = np.clip(pitch, 0, 47)
    if side == "Left":
        ankle = stance.roll(pitch)
    else:
        ankle = np.tile(stance.ankle[side], (len(ticks), 1))
    x, z = combat.checked(data["pivot"], (2,))
    center = np.array([x, 0, z])
    turn = Rotation.from_euler("y", yaw[:, None], degrees=True)
    ankle = turn.apply(ankle - center) + center
    ankle[:, 1] += lift
    ankle[:, 2] += advance
    return np.column_stack([ankle, pitch, yaw, lift])


def motion(stance, data):
    ticks = np.r_[
        np.arange(2 * STEPS) / (2 * STEPS),
        np.arange(STEPS, TICKS[-1] * STEPS + 1) / STEPS,
    ]
    paths = {side: foot_path(stance, data, side, ticks) for side in SIDES}
    tr = stance.motion(
        data,
        ORDER,
        ticks,
        movement=TICKS,
        settle=True,
        steps=combat.Steps(stance, paths),
    )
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
    if data.keys() != set(PAIRS.values()):
        raise ValueError("Unexpected circular strike controls")
    binary = bytearray(actor.data)
    for name in ACTIONS:
        check_clock(name, actions[name][0])
        if name in PAIRS:
            # The game holds pose five and turns the actor until the sweep
            # reaches its final heading. Both arcs use the same local poses.
            source = PAIRS[name]
            forest_stage.share(doc, name, actions[name], clips[source], actions[source])
        else:
            times, tr = motion(stance, data[name])
            forest_stage.append(
                doc, binary, name, actions[name], times, tr, copied=[0, -1]
            )
            clips[name] = doc["animations"][-1]
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

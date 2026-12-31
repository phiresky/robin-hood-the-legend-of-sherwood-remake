"""Fit Robin's short staff exchanges to the guard on their six-frame clocks."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import SIDES
from leg_posture import orientation
from stock_playback import world_matrices

ACTIONS = {
    "ParryingRightSmalltalk": 61,
    "ParryingLeftSmalltalk": 62,
    "ParryingLowRightSmalltalk": 65,
    "ParryingLowLeftSmalltalk": 66,
    "StrikingRightSmalltalk": 59,
    "StrikingLeftSmalltalk": 60,
    "StrikingLowRightSmalltalk": 63,
    "StrikingLowLeftSmalltalk": 64,
}
TICKS = combat.MOVEMENT
STEPS = combat.STEPS
EXITS = [0, -1]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extra):
    """Frame four carries the event on the repeated contact pose."""
    if (
        extra["actionId"] != ACTIONS[name]
        or extra["actionDone"] != 4
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    ):
        raise ValueError(f"Unexpected staff exchange clock or cue for {name}")


def sequence(name):
    # Only the low parries revisit frame two. All strikes have a separate
    # recovery pose. Each exchange finishes at the waiting grip.
    fifth = 2 if ACTIONS[name] in (65, 66) else 4
    return [0, 1, 2, 3, 3, fifth, 0]


def join(stance, tr, ticks, width=TICKS[1], *, exit_only=False):
    """Carry the guard's distribution of thigh and shin twist into the turn.

    The knee solver and the guard agree on the joint positions. Their roll
    about each leg segment differs. Cancel each correction at the next
    joint so the ankle keeps its orientation throughout the transition.
    """
    distance = ticks[-1] - ticks
    t = (distance if exit_only else np.minimum(ticks, distance)) / width
    u = np.clip(t, 0, 1)
    strength = 1 - u**2 * (3 - 2 * u)
    endpoint = slice(-1, None) if exit_only else slice(0, 1)
    sample = world_matrices(stance.actor, {key: v[endpoint] for key, v in tr.items()})
    for side in SIDES:
        previous = Rotation.identity(len(ticks))
        for part in ("UpLeg", "Leg", "Foot"):
            name = side + part
            node = stance.actor.names[name]
            start = Rotation.from_matrix(orientation(sample[0, node]))
            guard = Rotation.from_matrix(orientation(stance.guard[0, node]))
            correction = (start.inv() * guard).as_rotvec()
            change = Rotation.from_rotvec(strength[:, None] * correction)
            key = name, "rotation"
            current = Rotation.from_quat(tr[key])
            tr[key] = (previous.inv() * current * change).as_quat()
            previous = change


def motion(stance, name, data):
    ticks = np.arange(TICKS[-1] * STEPS + 1) / STEPS
    order = sequence(name)
    tr = stance.motion(data, order, ticks, settle=True)
    join(stance, tr, ticks)
    for key, values in tr.items():
        values[EXITS] = stance.first[key][0]
        values[10 * STEPS] = values[7 * STEPS]
        if order[5] == 2:
            values[12 * STEPS] = values[5 * STEPS]
    return ticks / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ACTIONS)
    _, first, _ = read_tracks(actor, clips[GUARD])
    stance = combat.Stance(actor, first, prop_scale(actor, "RobinHood"))
    data = controls()
    if data.keys() != ACTIONS.keys():
        raise ValueError("Unexpected set of staff exchange controls")
    binary = bytearray(actor.data)
    for name in ACTIONS:
        check_clock(name, actions[name][0])
        times, tr = motion(stance, name, data[name])
        forest_stage.append(doc, binary, name, actions[name], times, tr, copied=EXITS)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

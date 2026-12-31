"""Keep Robin's combat steps planted on four different playback clocks."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

import forest_guard as guard
import forest_stage
from forest_draw import pack
from halberd import prop_scale

FORWARD = "WalkingSword"
BACKWARD = "WalkingBackwardsSword"
RIGHT = "StrafingRightSword"
LEFT = "StrafingLeftSword"
REVERSE = {BACKWARD: FORWARD, LEFT: RIGHT}
FRAMES = 6
STEPS = 16
PERIOD = FRAMES * STEPS
STRIDE = 15


def sequence(name):
    """The two cycles share sample zero with the first frame of the guard."""
    if name not in (FORWARD, BACKWARD, RIGHT, LEFT):
        raise ValueError(f"Unknown combat step {name}")
    phase = np.arange(PERIOD + 1)
    if name in REVERSE:
        phase = PERIOD - STEPS - phase
    keys = phase % PERIOD
    if name in (LEFT, RIGHT):
        keys[keys != 0] += PERIOD - 1
    return keys


ORDER = {
    name: tuple(sequence(name)[::STEPS].tolist())
    for name in (FORWARD, BACKWARD, RIGHT, LEFT)
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def clock(native):
    if (
        len(native) != FRAMES + 1
        or native[0] != 0
        or not np.isfinite(native).all()
        or not (np.diff(native) > 0).all()
    ):
        raise ValueError("A combat step needs six positive frame durations")
    return np.interp(np.arange(PERIOD + 1), np.arange(FRAMES + 1) * STEPS, native)


def reverse_clock(source, native):
    """Play from pose five through zero and back to five with reversed holds."""
    clock(native)
    forward = clock(source)
    # Unwrap through the guard, which is the penultimate reverse key.
    index = PERIOD - STEPS - np.arange(PERIOD + 1)
    phase = forward[index % PERIOD] + (index // PERIOD) * forward[-1]
    # Match the speed on either side of the loop seam.
    knots = phase[0] - phase[::STEPS]
    x = np.r_[knots[-2] - knots[-1], knots, knots[-1] + knots[1]]
    y = np.r_[native[-2] - native[-1], native, native[-1] + native[1]]
    times = PchipInterpolator(x, y)(phase[0] - phase)
    times[::STEPS] = native
    # In a viewer the model walks in place. Adding uniform world travel
    # should leave the supporting toe fixed, despite different hold times.
    travel = phase / source[-1] + (times - native[-2]) / native[-1]
    return times, travel


def action(tracks, name, actions, px):
    native = actions[name][1]
    keys = sequence(name)
    motion = {key: values[keys] for key, values in tracks.items()}
    if name not in REVERSE:
        return clock(native), motion
    source = actions[REVERSE[name]][1]
    times, travel = reverse_clock(source, native)
    offset = np.zeros((len(times), 3))
    offset[:, 2 if name == BACKWARD else 0] = travel * STRIDE / px
    for key, values in motion.items():
        motion[key] = forest_stage.translated(key, values, offset)
    return times, motion


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ORDER)
    for name, (extras, _) in actions.items():
        distance = sum(frame[1] for frame in extras["frames"])
        if not extras["loop"] or distance != STRIDE:
            raise ValueError(f"{name} needs a repeating {STRIDE}-pixel combat step")
    tracks = guard.from_guard(actor, clips, controls(), 2 * (PERIOD - 1))
    binary = bytearray(actor.data)
    px = prop_scale(actor, "RobinHood")
    for name in ORDER:
        times, values = action(tracks, name, actions, px)
        forest_stage.append(
            doc, binary, name, actions[name], times, values, copied=sequence(name) == 0
        )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Recover Soldier A from each unconscious pose and return to the matching idle."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

import forest_stage
import shield_falls as falls
from forest_draw import pack
from forest_fall import check_clock, grounded
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_rows
from sprite_origin import NAME as ORIGIN

RISE = "StandingUp"
ARMED = "StandingUpSword"
IDLE = "WaitingUpright"
GUARD = "WaitingSword"
ACTIONS = {
    RISE: (
        49,
        [
            [0, 0, 0],
            [2, 0, 0],
            [3, 0, 0],
            [4, 0, 114],
            [2, 0, 0],
            [3, 0, 123],
            [2, 0, 0],
            [0, 0, 0],
        ],
    ),
    ARMED: (
        110,
        [
            [0, 0, 0],
            [2, 0, 0],
            [3, 0, 0],
            [4, 0, 0],
            [2, 0, 123],
            [3, 0, 0],
            [2, 0, 0],
            [0, 0, 0],
        ],
    ),
    IDLE: (3, [[6, 0, 0], [3, 0, 0], [3, 0, 0], [15, 0, 0], [4, 0, 0], [4, 0, 0]]),
    GUARD: (54, [[6, 0, 0], [2, 0, 0], [5, 0, 0], [12, 0, 0], [4, 0, 0], [4, 0, 0]]),
}
# In the first two ticks the hand passes over the belt and the blade
# travels around the top of the shield while the hand drops to brace.
KNOTS = np.r_[np.arange(16) / 8, np.arange(4, 47) / 2]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def extend(last, record, count, drawn):
    """Reuse the previous endpoint, including its world position and rotation signs."""
    motion = falls.rows(record, count, drawn)
    width = 7 * (3 if drawn else 2)
    previous = last[-width:].reshape(-1, 7)[:, 3:]
    current = motion[0, -width:].reshape(-1, 7)[:, 3:]
    if np.any((previous * current).sum(1) <= 0):
        raise ValueError("Broken rotation arc at the start of the action")
    return np.vstack((last, motion))


def breathe(name, values):
    """The last two drawings revisit poses 2 and 1 on a slower clock."""
    frames = ACTIONS[name][1]
    native = np.cumsum([0] + [f[0] + 1 for f in frames])
    phase = PchipInterpolator(
        np.r_[native[-2] - native[-1], native, native[-1] + native[1]],
        [1, 0, 1, 2, 3, 2, 1, 0, 1],
        extrapolate=False,
    )
    curve = CubicSpline(np.arange(4), values, bc_type="natural", extrapolate=False)
    ticks = np.arange(2 * native[-1] + 1) / 2
    return ticks, curve(np.clip(phase(ticks), 0, 3))


def sample(actor, first, px, skin, belt, values, drawn):
    curve = CubicSpline(KNOTS, values, bc_type="clamped", extrapolate=False)

    def evaluate(ticks):
        # Ease the gloved hand away from the sheathed crossguard. The
        # first and second drawings are just 40 ms apart.
        phase = (
            ticks if drawn else ticks - 0.44 * ticks * np.maximum(1.0 - ticks, 0.0) ** 2
        )
        tr = falls.pose(actor, first, px, skin, belt, curve(phase), drawn)
        for key, v in tr.items():
            v[ticks == 0] = first[key][0]
        return tr

    ticks, tr = grounded(actor, px, skin, 23, evaluate, np.arange(97) / 48)
    return ticks, {
        key: forest_stage.samples(a, key[1], len(ticks), copied=slice(1))
        for key, a in tr.items()
    }


def motions(actor, clips, px, data):
    if set(data) != set(ACTIONS):
        raise ValueError("Expected both recoveries and standing loops")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    belt = falls.side_belt(actor, px)
    landings = falls.controls()
    paths = {}
    for back, hold, rise, wait, drawn in (
        (falls.BACK, falls.FAINT, RISE, IDLE, False),
        (falls.DRAWN, falls.ARMED, ARMED, GUARD, True),
    ):
        _, first, _ = read_tracks(actor, clips[hold])
        if (ORIGIN, "translation") not in first or (
            "LeftCurl1",
            "rotation",
        ) not in first:
            raise ValueError("Expected Soldier A with equipped unconscious holds")
        last = falls.rows(landings[back], 31, drawn)[-1]
        up = extend(last, data[rise], len(KNOTS) - 1, drawn)
        t, tr = sample(actor, first, px, skin, belt, up, drawn)
        paths[rise] = t, tr

        knots = extend(up[-1], data[wait], 3, drawn)
        loop, values = breathe(wait, knots)
        idle = falls.pose(actor, first, px, skin, belt, values, drawn)
        for key, v in idle.items():
            v[[0, -1]] = tr[key][-1]
        paths[wait] = loop, idle
    return paths


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS, loop=name in (IDLE, GUARD))
    paths = motions(actor, clips, prop_scale(actor, "Soldier A00"), controls())
    binary = bytearray(actor.data)
    falls.replace(doc, binary, sources, paths, {}, copied=slice(1))
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

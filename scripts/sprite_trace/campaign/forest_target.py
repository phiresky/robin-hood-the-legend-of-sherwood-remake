"""Add Robin's two-handed practice strike on the seven-frame game clock."""

import argparse
import json
from pathlib import Path

import numpy as np

import forest_combat as combat
import forest_stage
from forest_draw import pack
from forest_guard import GUARD
from guard_restore_playback import read_tracks
from halberd import prop_scale

NAME = "HittingTarget"
TICKS = np.append(combat.MOVEMENT, 16)
# Frame four repeats the impact. The last two frames unwind to the start.
ORDER = [0, 1, 2, 3, 3, 1, 0]
STEPS = combat.STEPS


def check_clock(extra):
    if (
        extra["actionId"] != 139
        or extra["actionDone"] != 4
        or extra["loop"]
        or extra["frames"] != [[int(t) - 1, 0, 0] for t in np.diff(TICKS)]
    ):
        raise ValueError("Unexpected practice strike clock or event")


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def curves(data, ticks):
    return combat.curves(data, ORDER, ticks)


def recovery(ticks):
    """Spread the fast return over both ticks without shifting either key."""
    u = np.clip((ticks - 10) / 2, 0, 1)
    return ticks + 3.06 * u**2 * (1 - u) ** 2 * (1 - 2 * u)


def motion(actor, first, px, data):
    stance = combat.Stance(actor, first, px)
    # The last interval holds the opening stance. The actor can also
    # freeze its first frame while turning toward the target.
    clock = np.arange(TICKS[-1] * STEPS + 1) / STEPS
    ticks = np.minimum(clock, TICKS[-2])
    tr = stance.motion(data, ORDER, ticks, phase=recovery(ticks))
    # Keep identical native poses byte-for-byte equal through float32 export.
    for values in tr.values():
        values[10 * STEPS] = values[7 * STEPS]
        values[12 * STEPS] = values[2 * STEPS]
        values[14 * STEPS :] = values[0]
    return clock / 25, tr


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, (NAME,))
    check_clock(actions[NAME][0])
    _, first, _ = read_tracks(actor, clips[GUARD])
    times, values = motion(actor, first, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    forest_stage.append(doc, binary, NAME, actions[NAME], times, values)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

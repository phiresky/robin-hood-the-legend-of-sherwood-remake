"""Fit Little John's folded arms, idle variation and two-handed whistle.

The first two columns reach across the chest and fold the arms. The
next four bring both hands to the mouth. The last four move the right
hand to the chin and back, starting and ending at the folded pose.
"""

import argparse
from pathlib import Path

import numpy as np

from carryfit import subset
from guard_restore_ik import exp
from guard_restore_playback import read_tracks
from halberd import prop_scale
from shoulder_climb import pivot, plant_carrier
from shoulder_reach import arc, curve
from shoulder_ready import STAND, controls, inhale, replace_actions, traverse
from shoulder_support import ANCHOR
from stock_playback import world_matrices

FOLD = "TransitionWaitingUprightWaitingUprightBored"
OPEN = "TransitionWaitingUprightBoredWaitingUpright"
REST = "WaitingUprightBored"
RANDOM = "WaitingUprightBoredRandom"
WHISTLE = "Whistling"
ACTIONS = (FOLD, OPEN, REST, RANDOM, WHISTLE)
STEPS = 20
SIGNAL_STEPS = 16


def sweep(actor, tracks, world, node, parent, angles):
    pivot(actor, tracks, world, node, parent, exp(np.deg2rad(angles)))


def fold(actor, tracks, world, u):
    # The right arm passes over the other hand on the way to the sleeve.
    for side, pitch, yaw in (
        ("Left", 5 * arc(u, 1, 0.25), np.zeros_like(u)),
        ("Right", -8 * arc(u, 1, 0.05), -17 * arc(u, 1, 1.1)),
    ):
        sweep(
            actor,
            tracks,
            world,
            side + "Arm",
            side + "Shoulder",
            np.column_stack((pitch, yaw, np.zeros_like(u))),
        )


def stroke(actor, tracks, world, u):
    # Keep both wrists clear when the right elbow travels out and back.
    for side, pitch, yaw in (
        ("Left", [0.3, 0.85, 0, 0.55, 0.72], [0.96, 0.96, 0, 0.65, 1.05]),
        ("Right", [-1, -1.3, 0, -1, -1.3], [-3.85, -4.1, 0, -2, -5.5]),
    ):
        angles = np.zeros((len(u), 3))
        for i, (x, y) in enumerate(zip(pitch, yaw)):
            angles[:, :2] += np.outer(arc(u, i), [x, y])
        if side == "Right":
            angles[:, 1] -= 0.9 * arc(u, 4) * np.clip(2 * (u - 4) - 1, -1, 1)
        sweep(actor, tracks, world, side + "Arm", side + "Shoulder", angles)


def signal(actor, tracks, world, u):
    # Cup both hands around the mouth without crossing the fingertips.
    for side, sign in (("Left", 1), ("Right", -1)):
        angles = np.outer(2.4 * sign * arc(u, 3, 0.6), [0, 1, 0])
        sweep(actor, tracks, world, side + "ForeArm", side + "Arm", angles)


def pose_path(actor, idle, px, data, columns, steps, adjust):
    """Use the first idle key for unspecified joints and solve the legs."""
    u = np.arange((len(columns) - 1) * steps + 1) / steps
    tracks = {}
    for key, base in idle.items():
        rows = [
            base[0] if i is None or key not in data else data[key][i] for i in columns
        ]
        tracks[key] = curve(rows, u, key[1] == "rotation")
    world = world_matrices(actor, tracks)
    plant_carrier(actor, tracks, actor.transforms(), world, px)
    adjust(actor, tracks, world, u)
    for k, row in enumerate(columns):
        if row is None:
            for key, values in tracks.items():
                values[k * steps] = idle[key][0]
    return tracks


def whistle_timing(native):
    if len(native) != 11 or native[6] - native[5] <= 3 / 25:
        raise ValueError("Unexpected whistle timing")
    # Keep the hands at the lips through the sound cue, then use the
    # last three ticks of the long hold to start lowering the arms.
    times = np.insert(native, 6, native[6] - 3 / 25)
    return times, [0, 1, 2, 3, 4, 4, 4, 3, 2, 1, 0, 0]


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the unmodified model")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the shoulder ready pass")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, idle, _ = read_tracks(actor, clips[STAND])
    data = controls(__file__)
    if ANCHOR not in idle or data.keys() - idle.keys():
        raise ValueError("Missing articulated upright stance")
    px = prop_scale(actor, src.stem)
    entry = pose_path(actor, idle, px, data, [None, 0, 1], STEPS, fold)
    rest = {key: values[-1:] for key, values in entry.items()}
    variation = pose_path(
        actor, rest, px, data, [None, 6, 7, 8, 9, None], STEPS, stroke
    )
    call = pose_path(actor, idle, px, data, [None, 2, 3, 4, 5], SIGNAL_STEPS, signal)

    def make(name, native):
        if name == FOLD:
            return traverse(entry, native, [0, 1, 2, 2], STEPS)
        if name == OPEN:
            return traverse(entry, native, [2, 1, 0, 0], STEPS)
        if name == REST:
            return inhale(actor, rest, native, folded=True)
        if name == RANDOM:
            return traverse(variation, native, range(6), STEPS)
        if name == WHISTLE:
            return traverse(call, *whistle_timing(native), SIGNAL_STEPS)
        raise ValueError(name)

    replace_actions(actor, doc, dst, ACTIONS, make, loops=(REST,), breathing=(REST,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

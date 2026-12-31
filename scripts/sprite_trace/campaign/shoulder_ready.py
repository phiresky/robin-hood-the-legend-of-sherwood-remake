"""Join Little John's upright, helping and release poses to the shoulder lift.

The four authored columns are the upright stance, both reaches before
clasping, and the hands returning to the chest after the passenger jumps.
Use the lift itself for the cupped hands and both loaded poses.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from carryfit import subset
from forest_stage import samples
from guard_restore_ik import exp
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import save
from shoulder_climb import BOOST, pivot, plant_carrier
from shoulder_reach import curve
from shoulder_support import ANCHOR
from sprite_clock import game_keys
from stock_playback import world_matrices

STAND = "WaitingUpright"
ENTER = "TransitionWaitingUprightHelpingClimbing"
READY = "WaitingHelpingClimbing"
LEAVE = "TransitionHelpingClimbingWaitingUpright"
RELEASE = "TransitionWaitingCarryingOnShouldersWaitingUpright"
ACTIONS = (STAND, ENTER, READY, LEAVE, RELEASE)
STEPS = 20
BREATH_STEPS = 5


def controls():
    return {
        (node, kind): np.asarray(rows, dtype=float)
        for kind, group in json.loads(
            Path(__file__).with_suffix(".json").read_bytes()
        ).items()
        for node, rows in group.items()
    }


def transition(actor, top, data, px, release):
    """Build the approach or withdrawal with both boots planted."""
    u = np.arange(3 * STEPS + 1) / STEPS
    tracks = {}
    for key, values in top.items():
        # The passenger lifts off at full height, then John drops his
        # hands through the penultimate boost pose before standing up.
        g = data.get(key, np.tile(values[0], (4, 1)))
        if release:
            rows = np.vstack((values[5], values[4], g[3], g[0]))
        else:
            rows = np.vstack((g[:3], values[0]))
        tracks[key] = curve(rows, u, key[1] == "rotation")
    world = world_matrices(actor, tracks)
    plant_carrier(actor, tracks, actor.transforms(), world, px)
    if not release:
        # Keep the left hand just above the right as the palms overlap.
        t = np.clip((3 - u) / 0.85, 0, 1)
        split = 24 * t * (t - 1) * (1.7 - t)
        for side, sign in (("Left", 1), ("Right", -1)):
            swing = exp(np.outer(np.deg2rad(sign * split), [1, 0, 0]))
            pivot(actor, tracks, world, side + "ForeArm", side + "Arm", swing)
    for key, values in tracks.items():
        if release:
            values[[0, STEPS]] = top[key][[5, 4]]
        else:
            values[-1] = top[key][0]
    return tracks


def inhale(actor, entry, native):
    """Two breaths in twelve frames. Match the first and last velocities."""
    now = np.r_[
        np.linspace(
            native[:-1], native[1:], BREATH_STEPS, endpoint=False, axis=1
        ).ravel(),
        native[-1],
    ]
    phase = np.array([0, 1, 2, 3, 2, 1] * 2 + [0], dtype=float) / 3
    x = np.r_[native[-2] - native[-1], native, native[-1] + native[1]]
    amount = PchipInterpolator(x, np.r_[phase[-2], phase, phase[1]])(now)
    tracks = {key: np.tile(v[0], (len(now), 1)) for key, v in entry.items()}
    world = world_matrices(actor, tracks)
    change = np.array([-1.2, 0.3, 0.25])
    for name, parent, angles in (
        ("Spine02", "Hips", 0.3 * change),
        ("Spine01", "Spine02", 0.3 * change),
        ("Spine", "Spine01", 0.4 * change),
        ("Head", "neck", [-0.26, 0, 0]),
        ("LeftShoulder", "Spine", [0, 0.08, 0.22]),
        ("RightShoulder", "Spine", [0, -0.28, -0.11]),
    ):
        pivot(
            actor,
            tracks,
            world,
            name,
            parent,
            exp(np.outer(amount, np.deg2rad(angles))),
        )
    for key, values in tracks.items():
        values[:: 6 * BREATH_STEPS] = entry[key][0]
    return now, tracks


def motion(actor, entry, release, name, native):
    if name not in ACTIONS or len(native) != {STAND: 13, READY: 2}.get(name, 5):
        raise ValueError(f"Unexpected timing for {name}")
    if name == STAND:
        return inhale(actor, entry, native)
    if name == READY:
        return native, {k: v[[-1, -1]] for k, v in entry.items()}
    tracks = release if name == RELEASE else entry
    order = np.arange(3 * STEPS + 1)
    if name == LEAVE:
        order = order[::-1]
    order = np.r_[order, order[-1]]
    # Ease the ends of each interval while preserving the original
    # asymmetric pause lengths in the reverse motion.
    u = np.arange(STEPS, dtype=float) / STEPS
    u += 0.42 * (np.arccos(1 - 2 * u) / np.pi - u)
    ticks = native[:3, None] + np.outer(np.diff(native[:4]), u)
    now = np.r_[ticks.ravel(), native[3:]]
    return now, {key: values[order] for key, values in tracks.items()}


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the unmodified model")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the shoulder climb pass")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    px = prop_scale(actor, src.stem)
    times, boost, _ = read_tracks(actor, clips[BOOST])
    keys = game_keys(clips[BOOST]["extras"], times)
    data = controls()
    if data.keys() - boost.keys() or len(keys) != 7:
        raise ValueError("Missing shoulder climb poses or tracks")
    top = {k: v[keys].astype(float) for k, v in boost.items()}
    entry = transition(actor, top, data, px, False)
    release = transition(actor, top, data, px, True)
    for key, values in release.items():
        values[-1] = entry[key][0]
    binary = bytearray(actor.data)
    for name in ACTIONS:
        clip = clips[name]
        old, source, modes = read_tracks(actor, clip)
        extra = clip["extras"]
        if (
            extra["loop"] != (name in (STAND, READY))
            or ANCHOR in source
            or source.keys() - top.keys()
            or set(modes.values()) != {"LINEAR"}
        ):
            raise ValueError(f"Unexpected input tracks for {name}")
        native = old[game_keys(extra, old)]
        now, tracks = motion(actor, entry, release, name, native)
        now = np.asarray(now, dtype="<f4")
        indices = game_keys(extra, now)
        if not np.array_equal(now[indices], native):
            raise ValueError(f"Changed a native time in {name}")
        copied = np.zeros(len(now), dtype=bool)
        copied[indices[::6] if name == STAND else indices] = True
        rows = {k: samples(v, k[1], len(now), copied=copied) for k, v in tracks.items()}
        write_tracks(actor, doc, binary, clip, old, source, now, rows)
    save(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Fit Little John's footfalls, arm swing and stowed staff on the upright rig.

The two strides and six transitions have their own measured poses. Stairs and
turns replay selected walking poses on different clocks. Keep the floor fixed
in the GLB and register the sprite separately with its projection origin.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

from carryfit import subset
from forest_draw import pack
from forest_gait import place
from forest_pack import (
    FASTER,
    RUN,
    SLOWER,
    STAIRS,
    START,
    START_RUN,
    STOP,
    STOP_RUN,
    TURN,
    WALK,
)
from guard_restore_playback import read_tracks
from halberd import prop_scale
from shoulder_ready import STAND, replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

SIDES = ("Left", "Right")
# Rest-to-level rotations of John's boots, in radians.
SOLES = {
    "Left": (0.0003652291, -0.2473135727, 0.0132071450),
    "Right": (0.0035235715, 0.2218461667, -0.0083639457),
}
JOINTS = ("Spine02", "Spine01", "Spine", "neck", "Head") + tuple(
    side + joint for side in SIDES for joint in ("Shoulder", "Arm", "ForeArm", "Hand")
)
JOINS = {
    START: (STAND, WALK),
    STOP: (WALK, STAND),
    START_RUN: (STAND, RUN),
    STOP_RUN: (RUN, STAND),
    FASTER: (WALK, RUN),
    SLOWER: (RUN, WALK),
}
WALK_POSES = {
    STAIRS: (0, 2, 4, 7, 9, 11, 13, 15, 18, 20),
    TURN: (0, 2, 4, 9, 11, 13, 15, 20),
}
LOOPS = (WALK, RUN, STAIRS)
# Game ticks at the native poses and closing key, then distance at each pose.
TIMING = {
    WALK: (range(23), [4] * 22),
    RUN: (range(17), [7] * 16),
    STAIRS: (range(11), [5] * 10),
    TURN: (range(9), [0] * 8),
    START: (range(4), [0, 0, 2]),
    STOP: ((0, 1, 3, 4), [0] * 3),
    START_RUN: ((0, 1, 3, 5, 6), [0, 2, 3, 4]),
    STOP_RUN: ((0, 1, 2, 3, 5, 7, 9, 11, 12), [7, 7, 6, 5, 4, 3, 2, 0]),
    FASTER: ((0, 1, 3, 4), [4] * 3),
    SLOWER: ((0, 1, 3, 5, 7, 9, 10), [7, 7, 7, 6, 5, 4]),
}
SUBSTEPS = 4


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clock(name, extras):
    ticks, distance = TIMING[name]
    frames = extras["frames"]
    if (
        extras["loop"] != (name in LOOPS)
        or [f[1] for f in frames] != distance
        or not np.array_equal(np.diff(ticks), [f[0] + 1 for f in frames])
    ):
        raise ValueError(f"Unexpected {name} timing or distance")


def blocks(name, rows, sizes, stride):
    """Use one copy of each stride and keep both ends of a transition."""
    ticks = TIMING[name][0]
    loop = name in LOOPS
    end = ticks[-1 if loop else -2] * SUBSTEPS
    keys = range(0, end + int(not loop), stride)
    if len(rows) != len(keys):
        raise ValueError(f"Incomplete {name} controls")
    values = []
    for expected, (index, *parts) in zip(keys, rows, strict=True):
        if index != expected or tuple(map(len, parts)) != sizes:
            raise ValueError(f"Bad {name} control at sample {expected}")
        values.append([x for part in parts for x in part])
    data = np.asarray(values, dtype=float)
    if data.shape != (len(rows), sum(sizes)) or not np.isfinite(data).all():
        raise ValueError(f"Invalid {name} control values")
    if loop:
        data = np.vstack((data, data[0]))
    return np.hsplit(data, np.cumsum(sizes)[:-1])


def rotations(actor, node, angles):
    rest = actor.nodes[actor.names[node]].rotation or [0, 0, 0, 1]
    return (
        Rotation.from_rotvec(angles, degrees=True) * Rotation.from_quat(rest)
    ).as_quat()


def fingers(tracks, name, grip, ends):
    """Use the staff grip to define each finger's curl axis."""
    phase = np.linspace(0, 1, len(tracks["Hips", "rotation"]))
    for key in tracks:
        node, _ = key
        if "Curl" not in node:
            continue
        if ends is None:
            base, amplitude = (0.54, 0.16) if name == WALK else (0.82, 0.1)
            offset = amplitude * np.sin(2 * np.pi * phase - 0.35)
            angle = base * (1 + offset if node.startswith("Left") else 1 - offset)
            turn = np.outer(angle, Rotation.from_quat(grip[key][0]).as_rotvec())
        else:
            a, b = (Rotation.from_quat(p[key][0]).as_rotvec() for p in ends)
            turn = a + np.outer(phase**2 * (3 - 2 * phase), b - a)
        tracks[key] = Rotation.from_rotvec(turn).as_quat()


def pose_path(actor, name, data, px, idle, grip, ends=None):
    hips, origin, tilt, staff, axis, left, right = blocks(
        name, data["steps"], (3, 3, 3, 3, 3, 8, 8), 1
    )
    count = len(hips)
    tracks = {key: np.tile(row[0], (count, 1)) for key, row in idle.items()}
    tracks["Hips", "translation"] = hips * (100 / px)
    tracks[ORIGIN, "translation"] = origin / px
    tracks["Staff", "translation"] = staff / px
    tracks["Hips", "rotation"] = rotations(actor, "Hips", tilt)
    tracks["Staff", "rotation"] = rotations(actor, "Staff", axis)

    # The upper body follows a smooth curve even when the sprite holds a pose.
    upper = np.hstack(blocks(name, data["upper"], (15, 12, 12), SUBSTEPS))
    spline = CubicSpline(
        np.arange(len(upper)) * SUBSTEPS,
        upper,
        bc_type="periodic" if ends is None else "natural",
    )
    angles = spline(np.arange(count)).reshape(count, len(JOINTS), 3)
    for j, node in enumerate(JOINTS):
        tracks[node, "rotation"] = rotations(actor, node, angles[:, j])
    fingers(tracks, name, grip, ends)

    bind = actor.transforms()
    world = world_matrices(actor, tracks)
    for side, values in zip(SIDES, (left, right), strict=True):
        level = Rotation.from_rotvec(SOLES[side]).as_matrix()
        place(actor, bind, world, px, side, values, tracks, level=level)

    for key, values in tracks.items():
        if ends is None:
            values[-1] = values[0]
        else:
            # Join the two complete poses exactly, including the fingers and staff.
            values[0], values[-1] = (end[key][0] for end in ends)
    return tracks


def retime(name, native, walk):
    """Carry all intermediate walk samples across the shorter sprite clocks."""
    phases = np.asarray(WALK_POSES[name]) * SUBSTEPS
    if name == STAIRS:
        phases = np.r_[phases, len(walk["Hips", "rotation"]) - 1]
        # Wrap by one interval so the loop seam has a continuous playback rate.
        x = np.r_[phases[-2] - phases[-1], phases, phases[1] + phases[-1]]
        y = np.r_[native[-2] - native[-1], native, native[1] + native[-1]]
    else:
        # Mirror the final interval. Without the extra knot the long last
        # swing reaches a zero time derivative just before the held pose.
        x = np.r_[phases, 2 * phases[-1] - phases[-2]]
        y = np.r_[native[:-1], 2 * native[-2] - native[-3]]
    sample = np.arange(phases[-1] + 1)
    times = PchipInterpolator(x, y)(sample)
    times[phases] = native[: len(phases)]
    if name == TURN:
        times = np.r_[times, native[-1]]
        sample = np.r_[sample, sample[-1]]
    return times, {key: row[sample] for key, row in walk.items()}


def clock(name, native, paths):
    if name in WALK_POSES:
        return retime(name, native, paths[WALK])
    ticks = np.asarray(TIMING[name][0]) * SUBSTEPS
    rows = paths[name]
    samples = np.arange(len(rows["Hips", "rotation"]))
    if name in JOINS:
        samples = np.r_[samples, samples[-1]]
        ticks[-1] = len(samples) - 1
    times = np.arange(len(samples)) / (25 * SUBSTEPS)
    times[ticks] = native
    return times, {key: values[samples] for key, values in rows.items()}


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the upright gestures")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    for name in TIMING:
        check_clock(name, clips[name]["extras"])
    _, idle, _ = read_tracks(actor, clips[STAND])
    _, grip, _ = read_tracks(actor, clips["WaitingSword"])
    if (ORIGIN, "translation") not in idle or any(
        (side + "Curl1", "rotation") not in idle for side in SIDES
    ):
        raise ValueError("Missing articulated upright stance")
    data = controls()
    px = prop_scale(actor, src.stem)
    paths = {STAND: idle}
    for name in (WALK, RUN):
        paths[name] = pose_path(actor, name, data[name], px, idle, grip)
    for name, pair in JOINS.items():
        ends = tuple(paths[k] for k in pair)
        paths[name] = pose_path(actor, name, data[name], px, idle, grip, ends)

    replace_actions(
        actor,
        doc,
        dst,
        TIMING,
        lambda name, times: clock(name, times, paths),
        loops=LOOPS,
        finish=lambda dest, model, binary: pack(model, binary, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

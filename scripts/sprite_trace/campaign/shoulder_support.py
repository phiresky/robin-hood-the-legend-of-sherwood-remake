"""Fit Robin and Little John's independent shoulder balance loops together."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import shoulder_stride as stride
from carryfit import subset
from forest_stance import SOLES, Leg, knee_direction
from guard_restore_ik import exp, turn, unit
from guard_restore_playback import insert, midpoint, read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import append_track, save, validate
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

HOLD = "WaitingCarryingOnShoulders"
RIDE = "WaitingOnShoulders"
ANCHOR = ORIGIN, "translation"


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def constant(x, n):
    return np.repeat(np.asarray(x, dtype=float)[None], n, axis=0)


def hold(data, px, n):
    """The braced hands and shoulder line are common to idle and walk."""
    tracks = {
        (name, kind): constant(x, n)
        for kind, nodes in data["support"].items()
        for name, x in nodes.items()
    }
    tracks[ANCHOR] = constant(data["origin"], n) / px
    return tracks


def repeat_spline(native, data):
    values = np.asarray(data, dtype=float)
    closed = np.concatenate((values, values[:1]))
    curve = CubicSpline(native, closed, bc_type="periodic")
    return curve(np.arange(native[-1] + 1))


def shaft(tracks, data, px, native):
    """Follow the shaft visible across facings and keep it outside the hips."""
    line = repeat_spline(native, data["shaft"])
    depth = repeat_spline(native, data["shaftClearance"])
    key = "Staff", "translation"
    center = tracks[key].astype(float) * px
    center[:, :2] += 0.32 * (line[:, :2] - center[:, :2])
    center[:, 2] -= 0.065 + depth
    tracks[key] = center / px
    key = "Staff", "rotation"
    rotation = Rotation.from_quat(tracks[key]).as_matrix()
    direction = rotation[:, :, 1]
    goal = unit(direction + 0.32 * (line[:, 3:] - direction))
    tracks[key] = Rotation.from_matrix(exp(turn(direction, goal)) @ rotation).as_quat()


def balance(actor, original, px, native, data):
    """Preserve the upper-body balance motion with both soles on the cape."""
    chosen = np.ones(native[-1], dtype=bool)
    tracks = {}
    for key, x in original.items():
        values = x.astype(float)
        mid = midpoint(values, key[1] == "rotation", "LINEAR")
        tracks[key] = insert(values, mid, chosen)
    shaft(tracks, data, px, 2 * native)
    n = 2 * native[-1] + 1
    tracks[ANCHOR] = constant(data["origin"], n) / px
    tracks["Hips", "translation"] += 100 * tracks[ANCHOR]
    tracks["Staff", "translation"] += tracks[ANCHOR]
    bind = actor.transforms()
    world = world_matrices(actor, tracks)
    for side, row in data["soles"].items():
        tilt, _ = SOLES[side]
        level = Rotation.from_rotvec(tilt).as_matrix()
        yaw = Rotation.from_euler("y", row["yaw"], degrees=True).as_matrix()
        leg = Leg(actor, bind, world, px, side)
        leg.place(tracks, row["ankle"], yaw @ level, knee_direction(row["knee"]))
        toe = side + "ToeBase"
        node = actor.nodes[actor.names[toe]]
        tracks[toe, "rotation"] = constant(node.rotation or [0, 0, 0, 1], n)
    return tracks


def solve(actor, name, extra, times, original, data, px):
    native = game_keys(extra, times)
    if not extra["loop"] or ANCHOR in original:
        raise ValueError(f"Expected an unregistered loop for {name}")
    if name == HOLD:
        if len(native) != 2:
            raise ValueError("Expected one static support pose")
        return times, hold(data, px, len(times))
    refined = insert(
        times, (times[1:] + times[:-1]) * 0.5, np.ones(len(times) - 1, dtype=bool)
    )
    if name == stride.WALK:
        step = np.asarray(extra["frames"])[:, :2]
        if len(times) != stride.TICKS + 1 or not np.all(step == [0, stride.DISTANCE]):
            raise ValueError("Unexpected timing or travel for the shoulder walk")
        ticks = np.arange(len(refined)) / 2
        tracks = stride.walk(actor, px, hold(data, px, 1), ticks)
    elif name == RIDE:
        if not np.array_equal(native, np.arange(0, 33, 4)):
            raise ValueError("Expected eight balance poses with four samples each")
        tracks = balance(actor, original, px, native, data)
    else:
        raise ValueError(f"Unknown shoulder loop {name}")
    if not np.array_equal(refined[game_keys(extra, refined)], times[native]):
        raise ValueError(f"Changed a native time in {name}")
    return refined, tracks


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the unmodified model")
    actions = {"LittleJohn": (HOLD, stride.WALK), "RobinHood": (RIDE,)}
    if src.stem not in actions:
        raise ValueError("Use LittleJohn.glb or RobinHood.glb")
    actor, doc = subset(src, ())
    if ORIGIN not in actor.names:
        raise ValueError("Use the articulated preview with a sprite origin")
    px = prop_scale(actor, src.stem)
    binary = bytearray(actor.data)
    clips = {c["name"]: c for c in doc["animations"]}
    data = controls()
    for name in actions[src.stem]:
        clip = clips[name]
        old, original, modes = read_tracks(actor, clip)
        # A constant floor visibility marker can use STEP. It stays
        # constant at every inserted timestamp and keeps its sampler.
        if any(
            mode != "LINEAR"
            and not (
                mode == "STEP"
                and key == ("SpriteFloor", "scale")
                and np.all(original[key] == original[key][0])
            )
            for key, mode in modes.items()
        ):
            raise ValueError(f"Use smooth animation inputs for {name}")
        times, tracks = solve(actor, name, clip["extras"], old, original, data, px)
        if set(original) - tracks.keys():
            raise ValueError(f"Lost a channel in {name}")
        tracks = {
            key: validate(x, key[1], len(times) - 1, True) for key, x in tracks.items()
        }
        if len(old) == len(times):
            for (node, kind), values in tracks.items():
                append_track(doc, binary, clip, (actor.names[node], kind), values)
        else:
            write_tracks(actor, doc, binary, clip, old, original, times, tracks)
    save(dst, doc, binary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

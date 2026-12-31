"""Fit a carrier to the paired pickup, shoulder rest, walk and drop."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carrier_stride import Stride
from carryfit import subset
from forest_draw import pack
from forest_stow import clock, interpolate
from guard_restore_ik import apply as transform
from guard_restore_ik import exp, turn, unit
from guard_restore_playback import insert, midpoint, read_tracks, write_tracks
from halberd import prop_scale
from leg_posture import orientation
from merry_restore_playback import grip
from repair_cast import append_track, validate
from sequence_pair import HOLD, LOWER, RAISE, WALK
from sprite_clock import game_keys
from sprite_origin import add_origin
from stock_playback import world_matrices

ACTIONS = (RAISE, HOLD, WALK, LOWER)
STEPS = 16


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_layout(name, extras, data):
    waits = [f[0] for f in extras["frames"]]
    frames = data["frames"]
    if (
        waits != frames[name]
        or extras["loop"] != (name in (WALK, HOLD))
        or frames[RAISE] != frames[LOWER][::-1]
        or len(frames[HOLD]) != 1
        or len(frames[WALK]) != len(data["soles"])
    ):
        raise ValueError(f"{name} has a different carrier clock")


def pickup(tracks, keys, data, frame):
    """Reuse the pickup clock in both directions. The last visible key holds."""
    ticks = np.r_[0, np.cumsum(np.asarray(data["frames"][RAISE]) + 1)]
    t = np.interp(frame, np.arange(len(ticks)), ticks)
    source = {k: v[keys[:-1]] for k, v in tracks.items()}
    for name, curve in data["upper"].items():
        if len(curve) != len(keys) - 1:
            raise ValueError(f"Unexpected {name} control count")
        source[name, "rotation"] = np.asarray(curve)
    result = {
        key: interpolate(values, key[1], ticks, t, False)
        for key, values in source.items()
    }
    # The supporting sleeve has to travel around the passenger's knee.
    # Its clearance controls are spaced within each sprite interval.
    count = (len(keys) - 2) * STEPS + 1
    for name, curve in data["support"].items():
        if len(curve) != count:
            raise ValueError(f"Invalid {name} support path")
        result[name, "rotation"] = interpolate(
            np.asarray(curve), "rotation", np.arange(count + 1), frame * STEPS, False
        )
    return result


def brace(frame):
    """Merry Man C starts with his right foot forward and steps back once."""
    t = frame.clip(0, 1)
    offsets = np.zeros((len(t), 2, 3))
    offsets[:, 1, 2] = 8.0 * (1.0 - t**2 * (3 - 2 * t))
    offsets[:, 1, 1] = 1.64 * np.sin(np.pi * t) ** 2
    return offsets


def pivot(frame):
    """John steps back on his left, turns on his right, then returns."""
    phase = (frame[:, None] - np.arange(4)).clip(0, 1)
    ease = phase**2 * (3 - 2 * phase)
    swing = np.sin(np.pi * phase) ** 2
    offsets = np.zeros((len(frame), 2, 3))
    for i, stride in enumerate(((3.6, -8.25), (0.36, 5.0))):
        distance = ease[:, i] - ease[:, 3 - i]
        offsets[:, i, 0] = stride[0] * distance
        offsets[:, i, 1] = 1.38 * (swing[:, i] + swing[:, 3 - i])
        offsets[:, i, 2] = stride[1] * distance
    return offsets


def mount_staff(tracks, data, frame, px):
    """Follow the back while the passenger's arms and one boot cross the pole.

    The first two controls translate the attachment across the back in
    staff-local XZ. The others measure lateral tilt 18 native pixels up
    the shaft. Rotate the whole pole without stretching it or its grip.
    """
    curve = np.asarray(data["staff"], float)
    count = (len(data["frames"][RAISE]) - 1) * STEPS + 1
    if curve.shape != (count, 4) or not np.isfinite(curve).all():
        raise ValueError("Invalid staff clearance controls")
    x, z, dx, dz = interpolate(
        curve, "translation", np.arange(count + 1), frame * STEPS, False
    ).T
    key = "Staff", "rotation"
    basis = Rotation.from_quat(tracks[key]).as_matrix()
    offset = np.column_stack((x, np.zeros_like(x), z))
    direction = unit(np.column_stack((dx, np.full_like(dx, 18), dz)))
    adjust = exp(turn(np.broadcast_to([0, 1, 0], direction.shape), direction))
    tracks[key] = Rotation.from_matrix(basis @ adjust).as_quat()
    tracks["Staff", "translation"] += transform(basis, offset) / px


def registration(action, extras, times, data, px):
    """Use the sprite's measured origin while keeping world-space feet level."""
    origins = np.asarray(data["origins"], float)
    n = len(data["frames"][RAISE])
    if origins.shape != (n, 3) or not np.isfinite(origins).all():
        raise ValueError("Expected one sprite origin per pickup frame")
    frame = np.full(len(times), n - 1.0)
    if action in (RAISE, LOWER):
        keys = game_keys(extras, times)
        frame = np.interp(times, times[keys[:-1]], np.arange(n))
        if action == LOWER:
            frame = n - 1 - frame
    ticks = np.r_[0, np.cumsum(np.asarray(data["frames"][RAISE]) + 1)]
    t = np.interp(frame, np.arange(n), ticks[:-1])
    curve = interpolate(origins / px, "translation", ticks, t, False)
    return validate(curve, "translation", len(times) - 1, extras["loop"])


def pin_club(actor, px, tracks, rest):
    """Carry the club in the right hand at the same grasp as the standing idle."""
    world = world_matrices(actor, tracks)
    center, aim = grip(actor, px, world, "MerryManC", "Right")
    ref = orientation(rest[actor.names["Club"]])
    directions = np.broadcast_to(ref[:, 1], aim.shape)
    aligned = exp(turn(directions, aim)) @ ref
    tracks["Club", "rotation"] = Rotation.from_matrix(aligned).as_quat()
    tracks["Club", "translation"] = center / px


def grasp(actor, px, tracks, times, idle, rest):
    for key, values in idle.items():
        if key[0].startswith("RightCurl"):
            tracks[key] = np.repeat(values[:1], len(times), axis=0)
    if ("RightCurl1", "rotation") not in tracks:
        raise ValueError("Restore the club grip before the paired motions")
    pin_club(actor, px, tracks, rest)
    for _ in range(6):
        half = {k: midpoint(v, k[1] == "rotation", "LINEAR") for k, v in tracks.items()}
        pos = half["Club", "translation"]
        pin_club(actor, px, half, rest)
        drift = np.linalg.norm(pos - half["Club", "translation"], axis=1) * px
        select = drift > 0.02
        if not select.any():
            return times, tracks
        times = insert(times, (times[1:] + times[:-1]) * 0.5, select)
        tracks = {k: insert(v, half[k], select) for k, v in tracks.items()}
    raise ValueError("Club grip did not converge")


class Carrier:
    def __init__(self, actor, clips, name, data):
        if name not in ("MerryManC", "LittleJohn"):
            raise ValueError(f"Unknown carrier {name}")
        self.john = name == "LittleJohn"
        self.actor = actor
        self.data = data
        self.px = prop_scale(actor, name)
        self.stride = Stride(actor, self.px)
        self.source = {}
        for action in ACTIONS:
            clip = clips[action]
            check_layout(action, clip["extras"], data)
            times, values, modes = read_tracks(actor, clip)
            if set(modes.values()) != {"LINEAR"}:
                raise ValueError(f"Unexpected carrier interpolation in {action}")
            self.source[action] = times, values
        times, self.up = self.source[RAISE]
        self.keys = game_keys(clips[RAISE]["extras"], times)
        self.end = len(self.keys) - 2
        _, self.idle, _ = read_tracks(actor, clips["WaitingUpright"])
        self.rest = world_matrices(actor, {k: v[:1] for k, v in self.idle.items()})[0]
        self.hold = self.pose(np.asarray([float(self.end)]))

    def pose(self, frame):
        tracks = pickup(self.up, self.keys, self.data, frame)
        rest = np.flatnonzero(frame == self.end)
        if not len(rest):
            raise ValueError("Missing supported pose")
        steps = pivot(frame) if self.john else brace(frame)
        self.stride.plant(tracks, steps, int(rest[0]))
        if self.john:
            self.stride.ground(tracks, steps[:, :, 1] + 0.04)
            mount_staff(tracks, self.data, frame, self.px)
        return tracks

    def walking(self, extras):
        times, original = self.source[WALK]
        native = game_keys(extras, times)
        if len(native) != len(times):
            raise ValueError("Expected the native carrier walk before refinement")
        tracks = {k: v.astype(float) for k, v in original.items()}
        # The passenger uses a single held pose throughout the walking loop.
        # Maintain the shoulder and grasp while fitting this carrier's stride.
        for key, pose in self.hold.items():
            name = key[0]
            if name in ("Hips", "Spine02", "Spine01", "Spine") or name.endswith(
                ("Leg", "Foot", "ToeBase")
            ):
                continue
            tracks[key] = np.repeat(pose, len(times), axis=0)
        anchor = world_matrices(self.actor, self.hold)[0]
        self.stride.walk(tracks, anchor, self.data["soles"], self.data["smoothing"])
        return tracks

    def solve(self, name, extras):
        times, _ = self.source[name]
        if name == HOLD:
            tracks = {k: np.repeat(v, len(times), axis=0) for k, v in self.hold.items()}
        elif name == WALK:
            tracks = self.walking(extras)
        else:
            _, times, phase = clock(extras, times, STEPS)
            frame = np.minimum(self.end, phase)
            tracks = self.pose(self.end - frame if name == LOWER else frame)
        if not self.john:
            times, tracks = grasp(
                self.actor, self.px, tracks, times, self.idle, self.rest
            )
        game_keys(extras, times)
        return times, {
            k: validate(v, k[1], len(times) - 1, extras["loop"])
            for k, v in tracks.items()
        }

    def apply(self, doc, binary, clips):
        origin = add_origin(doc)
        for name in ACTIONS:
            clip = clips[name]
            old, original = self.source[name]
            times, tracks = self.solve(name, clip["extras"])
            if set(original) - set(tracks) or not np.isin(old, times).all():
                raise ValueError(f"Lost a channel or timestamp in {name}")
            if len(times) == len(old):
                for key, values in tracks.items():
                    append_track(
                        doc, binary, clip, (self.actor.names[key[0]], key[1]), values
                    )
            else:
                write_tracks(
                    self.actor, doc, binary, clip, old, original, times, tracks
                )
            offsets = registration(name, clip["extras"], times, self.data, self.px)
            append_track(doc, binary, clip, (origin, "translation"), offsets)


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output file for the fitted carrier")
    data = controls()
    if src.stem not in data:
        raise ValueError(f"No paired carrier measurements for {src.stem}")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    carrier = Carrier(actor, clips, src.stem, data[src.stem])
    binary = bytearray(actor.data)
    carrier.apply(doc, binary, clips)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

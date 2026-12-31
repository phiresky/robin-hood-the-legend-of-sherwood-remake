"""Join Robin's staff draw to combat guard and return the shaft over his shoulder."""

import argparse
import json
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

import forest_relax as staff
import forest_stage
import forest_transfer as transfer
from forest_draw import pack
from forest_grasp import Arm
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from stock_playback import world_matrices

RAISE = "TransitionRaisingSword"
LOWER = "TransitionLoweringSword"
GUARD = "WaitingSword"

# The common pickup ends at draw frame 3. The lower action backs out to
# frame 5 of the raise, then changes grips and crosses above the hat.
PICKUP = 48
READY = 96
SPIN = 128
OVERHEAD = 176
HOME = 208
ORDER = {
    RAISE: (0, 16, 32, PICKUP, 64, 80, READY, READY),
    LOWER: (READY, 80, SPIN, OVERHEAD, 0, 0),
    GUARD: (READY, HOME, HOME + 1, HOME + 2, HOME + 1, READY, READY),
}
COUNT = HOME + 3


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def fit(actor, base, px, data, count):
    """Use the same grip and wrist frames for every staff action."""
    tracks, latch = staff.equipment(base, px, data, count, np.arange(count))
    tracks[staff.CLASP, "translation"] = latch
    world = world_matrices(actor, tracks)
    hands = transfer.controls()
    shapes = staff.controls()
    for side in ("Right", "Left"):
        key = staff.rows(data[side], count, 18)
        reach, grip = key[:, :2].T
        if not np.all((0 <= grip) & (grip <= reach) & (reach <= 1)):
            raise ValueError(f"{side} closes before reaching the staff")
        chain = Arm(actor, world, side, px)
        staff.articulate(
            chain, tracks, hands[side], shapes[side], key[:, 2:], reach, grip
        )
    return tracks


def master(actor, clips, px, data):
    if (
        staff.CLASP not in actor.names
        or staff.DRAW not in clips
        or not 34.44 < px < 34.47
    ):
        raise ValueError("Use the articulated forest model after the idle staff draw")
    draw = clips[staff.DRAW]
    times, base, _ = read_tracks(actor, draw)
    if not np.array_equal(game_keys(draw["extras"], times)[:4], ORDER[RAISE][:4]):
        raise ValueError("Unexpected shared pickup path")
    prefix = PICKUP + 1
    fitted = fit(actor, base, px, data, COUNT - prefix)
    return {k: np.vstack([v[:prefix], fitted[k]]) for k, v in base.items()}


def from_guard(actor, clips, data, count, *, tail=()):
    """Share the exact guard pose across subsequent combat actions."""
    px = prop_scale(actor, "RobinHood")
    if GUARD not in clips or not 34.44 < px < 34.47:
        raise ValueError("Use the articulated forest model after the combat guard")
    times, base, _ = read_tracks(actor, clips[GUARD])
    fitted = fit(actor, base, px, data, count)
    ix = game_keys(clips[GUARD]["extras"], times)[list(tail)]
    return {k: np.vstack([v[:1], fitted[k], v[ix]]) for k, v in base.items()}


def intervals(order):
    """Replay a contiguous path in either direction, including timed holds."""
    result = []
    for start, end in pairwise(order):
        if start == end:
            result.append(np.array([start, end]))
        else:
            step = 1 if end > start else -1
            result.append(np.arange(start, end + step, step))
    return result


def sequence(intervals):
    return np.concatenate([ix[:-1] for ix in intervals] + [intervals[-1][-1:]])


def paced(actor, tracks, intervals, native, *, finger=None, uniform=False):
    """Keep the original clock and optionally pace paths by hand and tip travel."""
    if len(native) != len(intervals) + 1 or not np.all(np.diff(native) > 0):
        raise ValueError("Each interval needs its own positive duration")
    path = sequence(intervals)
    motion = {k: v[path] for k, v in tracks.items()}
    if uniform and finger is not None:
        raise ValueError("Choose either measured finger travel or uniform timing")
    distance = (
        np.zeros(len(path) - 1) if uniform else staff.motion(actor, motion, len(path))
    )
    if finger is not None:
        # A palm can stay on the shaft while its fingers open. Include
        # fingertip travel in metres so the release gets time to happen.
        distance = np.hypot(distance, np.diff(finger[path]))
    weight = 0.68 if finger is None else 0.86
    times = []
    offset = 0
    for i, ix in enumerate(intervals):
        n = len(ix) - 1
        travel = distance[offset : offset + n]
        if n < 1 or (i and intervals[i - 1][-1] != ix[0]):
            raise ValueError("Broken staff path")
        dt = np.full(n, 1 / n)
        if travel.sum() > 0:
            dt = (1 - weight) * dt + weight * travel / travel.sum()
        u = np.r_[0, np.cumsum(dt[:-1])]
        times.extend(native[i] + u * (native[i + 1] - native[i]))
        offset += n
    return np.asarray(times + [native[-1]], dtype="<f4"), motion


def breathe(tracks, native):
    """Vary the breathing rate continuously and hold the duplicated last pose."""
    order = ORDER[GUARD]
    if len(native) != len(order):
        raise ValueError("Unexpected combat idle length")
    depth = np.array([0, 1, 2, 3, 2, 0, 0])
    curve = PchipInterpolator(native, depth)
    keys = []
    for i, (start, end) in enumerate(pairwise(order)):
        if start == end:
            keys.append((native[i], start, end, 0.0))
            continue
        for t in np.linspace(float(native[i]), float(native[i + 1]), 8, endpoint=False):
            u = (float(curve(t)) - depth[i]) / (depth[i + 1] - depth[i])
            keys.append((t, start, end, u))
    keys.append((native[-1], order[-1], order[-1], 0.0))
    times, lo, hi, u = map(np.asarray, zip(*keys, strict=True))
    values = staff.sample(tracks, lo, hi, u[:, None])
    # Keep authored keys on the same rounding path as the two transitions.
    for k, v in values.items():
        v[u == 0] = tracks[k][lo[u == 0]]
    return times.astype("<f4"), values


def action(actor, tracks, name, native):
    if name == GUARD:
        return breathe(tracks, native)
    if name == RAISE:
        intervals = [np.arange(i, i + 17) for i in range(0, READY, 16)] + [
            np.array([READY, READY])
        ]
    elif name == LOWER:
        intervals = [
            np.arange(READY, 79, -1),
            np.r_[80, READY + 1 : SPIN + 1],
            np.arange(SPIN, OVERHEAD + 1),
            np.r_[OVERHEAD:HOME, 0],
            np.array([0, 0]),
        ]
    else:
        raise ValueError(f"Unknown staff action {name}")
    return paced(actor, tracks, intervals, native)


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, ORDER)
    tracks = master(actor, clips, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    copied = {RAISE: slice(PICKUP + 1), LOWER: slice(-2, None), GUARD: slice(0)}
    for name in ORDER:
        times, values = action(actor, tracks, name, actions[name][1])
        forest_stage.append(
            doc, binary, name, actions[name], times, values, copied=copied[name]
        )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

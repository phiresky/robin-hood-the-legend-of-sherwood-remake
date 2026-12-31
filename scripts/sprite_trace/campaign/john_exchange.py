"""Fit Little John's short staff exchanges on their six-pose game clock.

The first pose is the standing guard. Hold the strike across two identical
sprite keys and return to guard at the closing key. Follow the measured
grip along one oriented pole, even when the ends cross in projection.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import john_combat as combat
from carryfit import subset
from forest_draw import pack
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_footwork import follow_mass, rear_sole
from john_gait import JOINTS, SIDES, rotations
from john_guard import WAIT
from john_guard import controls as guard
from shoulder_ready import replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

RIGHT, LEFT = "ParryingRightSmalltalk", "ParryingLeftSmalltalk"
LOW_RIGHT, LOW_LEFT = "ParryingLowRightSmalltalk", "ParryingLowLeftSmalltalk"
PARRIES = (RIGHT, LEFT, LOW_RIGHT, LOW_LEFT)
SWING_RIGHT, SWING_LEFT = "StrikingRightSmalltalk", "StrikingLeftSmalltalk"
LOW_SWING_RIGHT, LOW_SWING_LEFT = (
    "StrikingLowRightSmalltalk",
    "StrikingLowLeftSmalltalk",
)
STRIKES = (SWING_RIGHT, SWING_LEFT, LOW_SWING_RIGHT, LOW_SWING_LEFT)
ACTIONS = PARRIES + STRIKES
TICKS = np.array([0, 2, 5, 7, 10, 12, 14])
# In the two low parries the recovery sprite repeats the first windup.
LOW = (LOW_RIGHT, LOW_LEFT)
SUBDIVISIONS = {
    RIGHT: 6,
    LEFT: 8,
    LOW_RIGHT: 8,
    LOW_LEFT: 12,
    SWING_RIGHT: 10,
    SWING_LEFT: 10,
    LOW_SWING_RIGHT: 12,
    LOW_SWING_LEFT: 12,
}


def check_clock(name, extra):
    frames = [[int(duration - 1), 0, 0] for duration in np.diff(TICKS)]
    if name not in ACTIONS or extra["loop"] or extra["frames"] != frames:
        raise ValueError(f"Unexpected staff exchange clock for {name}")


def release(ticks):
    """Clear the shaft through the space between the fingers and the thumb.

    The left hand visibly leaves the pole on the low left windup and on
    its repeated recovery pose. Offsets are measured in the palm frame.
    """
    x = np.interp(ticks, TICKS, [0, 1, 0, 0, 0, 1, 0])
    ramp = 0.245
    # Short acceleration and braking ramps keep the crossing speed bounded.
    u = np.where(
        x < ramp,
        0.5 * x**2 / ramp,
        np.where(x > 1 - ramp, 1 - ramp - 0.5 * (1 - x) ** 2 / ramp, x - 0.5 * ramp),
    ) / (1 - ramp)
    # Phase, across the palm, along the fingers, finger curl, thumb curl.
    gap = np.array(
        [
            [0, 0, 0, 1, 1],
            [0.038, 0.059, -0.06, 0.92, 1.10],
            [0.103, 0.27, -0.18, 0.72, 1.20],
            [0.189, 0.65, -0.32, 0.52, 1.25],
            [0.278, 1.26, -0.64, 0.35, 1.25],
            [0.371, 1.88, -1.23, 0.20, 1.25],
            [0.495, 2.28, -2.36, 0.15, 1.25],
            [0.755, 2.65, -4.48, 0.15, 1.20],
            [1.0, 3.56, -6.54, 0.21, 1.17],
        ]
    )
    curve = PchipInterpolator(gap[:, 0], gap[:, 1:])(u)
    return np.column_stack((curve[:, :2], 5.75 * u)), curve[:, 2], curve[:, 3]


def fingers(name, tr, ticks):
    # Ease the thumbs away from the raised bands as the grips slide.
    t = np.minimum(np.minimum(ticks, ticks[-1] - ticks) / 1.7, 1)
    thumb = 1 + 0.037 * t**2 * (3 - 2 * t)
    curl = np.ones_like(thumb)
    if name in STRIKES:
        # Both grips slide over the bands as the striking end extends.
        u = np.minimum(np.minimum(ticks, ticks[-1] - ticks) / 1.62, 1)
        curl -= 0.058 * u**2 * (3 - 2 * u)
    offset = None
    if name == LOW_LEFT:
        offset, opened, opposed = release(ticks)
    for (node, kind), values in tr.items():
        if kind != "rotation" or "Curl" not in node:
            continue
        ratio = thumb if "Thumb" in node else curl
        if name == LOW_LEFT and node.startswith("Left"):
            ratio = ratio * (opposed if "Thumb" in node else opened)
        angle = Rotation.from_quat(values[0]).as_rotvec()
        values[:] = Rotation.from_rotvec(np.outer(ratio, angle)).as_quat()
    return offset


def arc(ticks, start, end):
    """Zero displacement and velocity at each end of a clearance move."""
    u = np.clip((ticks - start) / (end - start), 0, 1)
    return (4 * u * (1 - u)) ** 2


def clear_body(name, ticks, center):
    if name == LOW_LEFT:
        # A small lift between the two equal keys clears the leading thigh.
        center += np.outer(arc(ticks, 7, 10), [0.0, 0.39, 0.51])
    if name in (SWING_RIGHT, LOW_SWING_RIGHT):
        # Swing around the chest on the way up to the right shoulder.
        center += np.outer(arc(ticks, 0, 2), [-1.3, -0.25, 2.52])
    if name == LOW_SWING_RIGHT:
        # Lead with the left forearm through the low sweep and recovery.
        center += np.outer(arc(ticks, 10, 12), [0.83, 0.13, 0.86])
        turn = arc(ticks, 5.46, 7) + arc(ticks, 10, 11.4)
        center += np.outer(turn, [0.49, 0.1, 0.76])


def motion(a, px, first, heel, name, data):
    steps = SUBDIVISIONS[name]
    ticks = np.arange(steps * TICKS[-1] + 1) / steps
    order = [0, 1, 2, 3, 3, 1 if name in LOW else 4, 0]
    origin, staff, stance, joints = guard()
    opening = stance[0]

    def curve(start, controls):
        values = np.asarray(controls, dtype=float)
        if (
            values.shape != (max(order), *np.shape(start))
            or not np.isfinite(values).all()
        ):
            raise ValueError(f"Bad staff pose table for {name}")
        keys = np.concatenate((np.asarray(start)[None], values))
        return combat.blend(TICKS, keys[order], 0.14, ticks)

    tr = {k: np.tile(row[0], (len(ticks), 1)).astype(float) for k, row in first.items()}
    tr[ORIGIN, "translation"] = curve(origin, data["origin"]) / px
    tr["Hips", "translation"] = curve(opening[:3], data["hips"]) * (100 / px)
    for joint in ("Hips", *JOINTS):
        path = curve(joints[joint][0], data["joints"][joint])
        tr[joint, "rotation"] = rotations(a, joint, path)
    rod = curve(np.r_[staff[0, :3], 0.0, 0.0, 0.0], data["staff"])
    clear_body(name, ticks, rod[:, :3])
    tr["Staff", "translation"] = rod[:, :3] / px
    rot = ("Staff", "rotation")
    tr[rot] = (
        Rotation.from_rotvec(rod[:, 3:], degrees=True)
        * Rotation.from_quat(first[rot][0])
    ).as_quat()

    offset = fingers(name, tr, ticks)
    stations = curve(opening[5:7], data["grip"])
    world = world_matrices(a, tr)
    for j, side in enumerate(SIDES):
        combat.lock_hand(
            a,
            tr,
            world,
            px,
            side,
            stations[:, j],
            palm_offset=offset if side == "Left" else None,
        )

    rear, lead = combat.BOOTS
    pitch = np.maximum(curve(rear[3], data["heel"]), rear[3])
    if name == LOW_SWING_RIGHT:
        pitch += 1.7 * arc(ticks, 7, 10)
    knees = curve(opening[3:5], data["knees"])
    feet = {
        "Left": heel(pitch),
        "Right": np.tile(np.insert(lead, 6, 0.0), (len(ticks), 1)),
    }
    for j, side in enumerate(SIDES):
        feet[side][:, 6] = knees[:, j]
    base = combat.center(a, world_matrices(a, {k: r[:1] for k, r in first.items()}), px)
    mass = np.vstack([np.zeros(3), data["balance"], np.zeros(3)])
    # Parries settle. Strikes carry momentum through the return to guard.
    boundary = "periodic" if name in STRIKES else "clamped"
    route = base + CubicSpline(np.arange(TICKS[-1] + 1), mass, bc_type=boundary)(ticks)
    follow_mass(a, px, tr, feet, route)
    for key, values in tr.items():
        values[[0, -1]] = first[key][0]
    return ticks / 25, tr


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the combat steps")
    a, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, first, _ = read_tracks(a, clips[WAIT])
    if any((side + "CurlThumb2", "rotation") not in first for side in SIDES):
        raise ValueError("Missing articulated grip on the guard pose")
    px = prop_scale(a, src.stem)
    heel = rear_sole(a, first, px)
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())
    if data.keys() != set(ACTIONS):
        raise ValueError("Incomplete staff exchange controls")

    def make(name, native):
        check_clock(name, clips[name]["extras"])
        times, tr = motion(a, px, first, heel, name, data[name])
        if not np.array_equal(times[TICKS * SUBDIVISIONS[name]].astype("<f4"), native):
            raise ValueError(f"Changed a native time in {name}")
        return times, tr

    replace_actions(
        a,
        doc,
        dst,
        ACTIONS,
        make,
        loops=(),
        finish=lambda dest, model, binary: pack(model, binary, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

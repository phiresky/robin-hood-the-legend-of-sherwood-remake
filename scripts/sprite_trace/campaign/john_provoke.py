"""Plant Little John's staff and beckon with the free hand in Provoking."""

import argparse
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import john_combat as combat
from carryfit import subset
from forest_draw import pack
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import rotations
from shoulder_ready import replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

ACTION = "Provoking"
# The return skips the fist on the hip, going straight back to the high swing.
POSES = [0, 1, 2, 3, 4, 5, 6, 5, 3, 1, 0, 0]
TICKS = [0, 3, 5, 8, 12, 16, 19, 21, 24, 28, 30, 33]
GRIP = 5.73


def controls():
    return combat.controls(__file__, count=7, columns=6, staff=3)


def clock(native):
    if not np.array_equal(native, np.asarray(TICKS, dtype="<f4") / 25):
        raise ValueError("Unexpected Provoking pose times")
    parts = []
    # The fast swings need finer keys for the interpolated wrist to stay on
    # the shaft. Keep the final pause as a single interval.
    for i, count in enumerate(np.diff(TICKS)[:-1]):
        steps = 4 if 2 <= i < 8 else 8
        parts.append(
            np.linspace(
                float(native[i]), float(native[i + 1]), count * steps, endpoint=False
            )
        )
    return np.concatenate([*parts, native[-2:]])


def gesture(native, times, points, *, blend=0.54):
    """Round the changes of direction while keeping both ends at rest."""
    y = points[POSES]
    slope = PchipInterpolator(native, y).derivative()(native)
    rate = np.diff(y, axis=0) / np.diff(native)[:, None]
    slope[1:-1] += blend * (0.5 * (rate[:-1] + rate[1:]) - slope[1:-1])
    slope[0] = slope[-2:] = 0
    return CubicHermiteSpline(native, y, slope)(times)


def swing(native, times, staff):
    # The two swings have different waits. Give each a continuous arc
    # through its high point and stop all motion while the tip is planted.
    path = np.tile(staff[2], (len(times), 1))
    for ids in ([0, 1, 2], [8, 9, 10]):
        keys = native[ids]
        arc = staff[np.minimum(np.asarray(POSES)[ids], 2)]
        moving = (times > keys[0]) & (times < keys[-1])
        path[moving] = CubicSpline(keys, arc, bc_type="clamped")(times[moving])
    path[times == native[0]] = path[times >= native[-2]] = staff[0]
    return path


def pose_path(actor, px, source, grip, native):
    origin, staff, stance, joints = controls()
    native = np.asarray(native, dtype=float)
    times = clock(native)
    tr = {key: np.tile(row[0], (len(times), 1)) for key, row in source.items()}
    tr[ORIGIN, "translation"] = np.tile(origin / px, (len(times), 1))
    body = gesture(native, times, stance[:, :5])
    tr["Hips", "translation"] = body[:, :3] * (100 / px)
    for name, keys in joints.items():
        tr[name, "rotation"] = rotations(actor, name, gesture(native, times, keys))
    path = swing(native, times, staff)
    tr["Staff", "translation"] = path[:, :3] / px
    tr["Staff", "rotation"] = rotations(actor, "Staff", path[:, 3:])

    # The thumb stays opposed while the fingers unfurl and curl inward.
    for (name, kind), values in grip.items():
        if not name.startswith("LeftCurl"):
            continue
        curl = stance[:, 5:]
        if "Thumb" in name:
            curl = np.maximum(0.38, curl)
        bend = Rotation.from_quat(values[0]).as_rotvec()
        amount = gesture(native, times, curl, blend=0)
        tr[name, kind] = Rotation.from_rotvec(amount * bend).as_quat()

    world = world_matrices(actor, tr)
    combat.plant(actor, tr, world, px, body[:, 3:5])
    combat.lock_hand(actor, tr, world, px, "Right", GRIP)
    return times, tr


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    if src.stem != "LittleJohn":
        raise ValueError("Use LittleJohn.glb after the upright gait")
    actor, doc = subset(src, ())
    clips = {c["name"]: c for c in doc["animations"]}
    _, source, _ = read_tracks(actor, clips[ACTION])
    _, grip, _ = read_tracks(actor, clips["WaitingSword"])
    px = prop_scale(actor, src.stem)
    if ("LeftCurl1", "rotation") not in grip or (
        "RightCurl1",
        "rotation",
    ) not in source:
        raise ValueError("Missing articulated staff grip")
    replace_actions(
        actor,
        doc,
        dst,
        [ACTION],
        lambda _, native: pose_path(actor, px, source, grip, native),
        loops=(),
        finish=lambda dest, model, data: pack(model, data, dest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

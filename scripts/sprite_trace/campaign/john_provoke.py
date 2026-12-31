"""Plant Little John's staff and beckon with the free hand in Provoking."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

from carryfit import subset
from forest_draw import pack
from forest_gait import place
from guard_restore_ik import arm, corrections, unit
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import JOINTS, SIDES, SOLES, rotations
from john_restore_playback import align, geometry
from shoulder_ready import replace_actions
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

ACTION = "Provoking"
# The return skips the fist on the hip, going straight back to the high swing.
POSES = [0, 1, 2, 3, 4, 5, 6, 5, 3, 1, 0, 0]
TICKS = [0, 3, 5, 8, 12, 16, 19, 21, 24, 28, 30, 33]
GRIP = 5.73


def controls():
    data = json.loads(Path(__file__).with_suffix(".json").read_bytes())

    def checked(values, shape):
        x = np.asarray(values, dtype=float)
        if x.shape != shape or not np.isfinite(x).all():
            raise ValueError(f"Expected finite control data of shape {shape}")
        return x

    return (
        checked(data["origin"], (3,)),
        checked(data["boots"], (2, 6)),
        checked(data["staff"], (3, 6)),
        checked(data["stance"], (7, 6)),
        {name: checked(data["rotations"][name], (7, 3)) for name in ("Hips", *JOINTS)},
    )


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
        controls = staff[np.minimum(np.asarray(POSES)[ids], 2)]
        moving = (times > keys[0]) & (times < keys[-1])
        path[moving] = CubicSpline(keys, controls, bc_type="clamped")(times[moving])
    path[times == native[0]] = path[times >= native[-2]] = staff[0]
    return path


def lock_hand(actor, tracks, world, px):
    """Keep the thumb along the shaft and the palm at a constant station."""
    staff = world[:, actor.names["Staff"]]
    direction = unit(staff[:, :3, 1])
    point = staff[:, :3, 3] * px + GRIP * direction
    nodes, anchors, bases, _ = arm(actor, "Right", world, px)
    center, axis = geometry(actor, "Right")
    pose = align(anchors, bases, center, axis, point, direction)
    for node, change in corrections(nodes, bases, pose):
        key = (actor.nodes[node].name, "rotation")
        q = Rotation.from_quat(tracks[key])
        tracks[key] = (q * Rotation.from_rotvec(change)).as_quat()


def pose_path(actor, px, source, grip, native):
    origin, boots, staff, stance, joints = controls()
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
    bind = actor.transforms()
    for i, side in enumerate(SIDES):
        foot = np.tile(boots[i], (len(times), 1))
        values = np.column_stack((foot, body[:, 3 + i], np.zeros(len(times))))
        level = Rotation.from_rotvec(SOLES[side]).as_matrix()
        place(actor, bind, world, px, side, values, tr, level=level)
    lock_hand(actor, tr, world, px)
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

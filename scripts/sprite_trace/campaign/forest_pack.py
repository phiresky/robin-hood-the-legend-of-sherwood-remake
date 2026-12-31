"""Keep Robin's strung bow on his back through upright locomotion.

The character and staff use the existing smooth clock. Joint corrections are
local rotation vectors. The bow and the point where its string bends are in
upper torso space so the bow follows the shoulder through a turn.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

from carryfit import subset
from forest_bow_path import DEPTH
from forest_draw import pack
from forest_transfer import rig_bow
from guard_restore_playback import read_tracks
from halberd import prop_scale
from leg_posture import orientation
from repair_cast import append_track, validate
from sprite_clock import game_keys
from stock_playback import world_matrices

WALK = "WalkingUpright"
STAIRS = "WalkingStairs"
TURN = "Turning"
RUN = "RunningUpright"
START = "TransitionWaitingUprightWalkingUpright"
STOP = "TransitionWalkingUprightWaitingUpright"
START_RUN = "TransitionWaitingUprightRunningUpright"
STOP_RUN = "TransitionRunningUprightWaitingUpright"
FASTER = "TransitionWalkingUprightRunningUpright"
SLOWER = "TransitionRunningUprightWalkingUpright"

# Native poses shared between the three walks. A turn samples the first
# interval more densely to clear the moving quiver.
WALK_POSES = {
    STAIRS: (0, 1, 2, 3, 9, 10, 11, 12, 13, 14, 20, 21),
    TURN: (0, 2, 4, 9, 11, 13, 15, 20),
}
COUNTS = {
    WALK: 22,
    RUN: 16,
    STAIRS: 12,
    TURN: 8,
    START: 2,
    STOP: 2,
    START_RUN: 2,
    STOP_RUN: 6,
    FASTER: 2,
    SLOWER: 6,
}
LOOPS = {WALK, RUN, STAIRS}
JOINTS = ("Head",) + tuple(
    side + joint for side in ("Left", "Right") for joint in ("Arm", "ForeArm", "Hand")
)
CORDS = ("Top string", "Bottom string")
BOW = ("Bow", *CORDS)
# Keep the rotation vector close to zero as the bow turns with the body.
BACK = np.diag([-1.0, 1.0, -1.0])


def samples(name):
    if name == TURN:
        return np.r_[0, np.arange(16, 41, 4), 41]
    last = COUNTS[name] * 4
    if name in LOOPS:
        return np.arange(0, last + 1, 4)
    return np.r_[np.arange(0, last, 4), last - 3]


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(data):
    out = {}
    for k, head, left, right, bow in data:
        if (
            k in out
            or not isinstance(k, int)
            or tuple(map(len, (head, left, right, bow))) != (3, 9, 9, 9)
        ):
            raise ValueError(f"Invalid control at sample {k}")
        values = np.asarray([*head, *left, *right, *bow], dtype=float)
        if values.shape != (30,) or not np.isfinite(values).all():
            raise ValueError(f"Invalid pose at sample {k}")
        out[k] = values
    return out


def curve(name, knots):
    keys = samples(name)
    loop = name in LOOPS
    end = int(keys[-1 if loop else -2])
    ix = sorted(knots)
    if not ix or ix[0] != 0 or ix[-1] > end:
        raise ValueError(f"Out-of-range controls for {name}")
    if len(ix) == 1 and name in (START, STOP, FASTER):
        return np.tile(knots[0], (keys[-1] + 1, 1))
    if not set(keys[:-1]).issubset(ix) or ix[-1] != end:
        raise ValueError(f"Missing native pose in {name}")
    values = np.stack([knots[j] for j in ix])
    spline = CubicSpline(ix, values, bc_type="periodic" if loop else "natural")
    out = spline(np.minimum(np.arange(keys[-1] + 1), end))
    out[ix] = values
    if not loop:
        out[-1] = out[end]
    return out


def motions(data):
    if set(data) != COUNTS.keys() - {STAIRS, START, FASTER}:
        raise ValueError("Unexpected upright motion set")
    poses = {name: rows(entry) for name, entry in data.items()}
    for name, sequence in WALK_POSES.items():
        native = samples(name)[:-1]
        shared = {k: poses[WALK][4 * i] for k, i in zip(native, sequence, strict=True)}
        if name == STAIRS:
            shared[samples(name)[-1]] = poses[WALK][0]
        if shared.keys() & poses.get(name, {}).keys():
            raise ValueError(f"Cannot replace a shared pose in {name}")
        poses.setdefault(name, {}).update(shared)
    poses[START] = {0: poses[START_RUN][0]}
    poses[FASTER] = {0: poses[START_RUN][4]}
    poses[SLOWER][0] = poses[RUN][0]
    poses[SLOWER][samples(SLOWER)[-2]] = poses[WALK][0]
    return {name: curve(name, values) for name, values in poses.items()}


def attach(tracks, chest, px, shape, controls):
    """Place handle and contact point, then tie both cords to the actual tips."""
    ref = orientation(chest)
    origin = chest[:, :3, 3] * px
    center = origin + np.einsum("nij,nj->ni", ref, controls[:, :3])
    rotation = ref @ Rotation.from_rotvec(controls[:, 3:6]).as_matrix() @ BACK
    contact = origin + np.einsum("nij,nj->ni", ref, controls[:, 6:])
    scale = np.tile(shape, (len(chest), 1))
    slack = contact - center + DEPTH * rotation[:, :, 2] * scale[:, 2, None]
    rig_bow(tracks, px, center, Rotation.from_matrix(rotation), scale, slack)
    for node in CORDS:
        tracks[node, "scale"][:, [0, 2]] *= 0.45


def fit(actor, source, px, shape, motion):
    if any(n in BOW for n, _ in source):
        raise ValueError("Expected an upright clip without a bow")
    chest = world_matrices(actor, source)[:, actor.names["Spine"]]
    result = {}
    for i, node in enumerate(JOINTS):
        change = motion[:, 3 * i : 3 * i + 3]
        if np.any(change):
            key = node, "rotation"
            base = Rotation.from_quat(source[key])
            result[key] = (base * Rotation.from_rotvec(change)).as_quat()
    attach(result, chest, px, shape, motion[:, -9:])
    return result


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the input rig intact")
    actor, doc = subset(src, ())
    extras = doc["asset"].setdefault("extras", {})
    if "forestPack" in extras:
        raise ValueError("Upright bow already attached")
    px = prop_scale(actor, "RobinHood")
    clips = {c["name"]: c for c in doc["animations"]}
    _, idle, _ = read_tracks(actor, clips["WaitingUpright"])
    shape = idle["Bow", "scale"][0]
    if not np.allclose(shape, [1.0, 0.935, 1.18]):
        raise ValueError("Expected the strung bow from the forest preview")
    binary = bytearray(actor.data)
    for name, motion in motions(controls()).items():
        clip = clips[name]
        times, source, _ = read_tracks(actor, clip)
        loop = name in LOOPS
        if (
            len(times) != len(motion)
            or clip["extras"]["loop"] != loop
            or not np.array_equal(game_keys(clip["extras"], times), samples(name))
        ):
            raise ValueError(f"Unexpected {name} clock. Use the smooth preview")
        changed = fit(actor, source, px, shape, motion)
        for (node, kind), values in changed.items():
            track = validate(values, kind, len(times) - 1, loop)
            append_track(doc, binary, clip, (actor.names[node], kind), track)
    extras["forestPack"] = 1
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Ground Soldier B's two fall sequences and keep his blade in both hands.

Each pair of upright and sword actions has identical sprite projections
and timing. A fatal backward fall and an unconscious pose differ in the
legs and the angle of the sword.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation

import forest_stage
from forest_draw import pack
from forest_fall import BONES, check_clock, floor, grounded
from forest_grasp import project
from forest_stance import register
from guard_restore_ik import apply, arm, corrections, transpose
from guard_restore_playback import read_tracks
from halberd import prop_scale
from halberd_hands import frame
from john_gait import rotations
from leg_posture import orientation
from skin import skin_rows
from sprite_origin import NAME as ORIGIN
from sprite_origin import add_origin
from stock_playback import world_matrices

FORWARD = "DyingUpright"
BACK = "FallingBackUpright"
DEAD = "BeingDead"
FAINT = "BeingUnconscious"
FLAT = "BeingDeadFallenBack"
STILL = [[1, 0, 0]]
PRIMARY = {
    FORWARD: (
        41,
        [
            [2, 0, 0],
            [1, 6, 0],
            [3, 6, 0],
            [2, 6, 0],
            [1, 6, 0],
            [1, 6, 0],
            [2, 6, 0],
            [1, 0, 0],
        ],
    ),
    BACK: (
        44,
        [[3, 0, 0], [1, 7, 0], [1, 7, 0], [1, 7, 0], [1, 7, 0], [2, 2, 0], [1, 0, 0]],
    ),
    FLAT: (45, STILL),
    DEAD: (47, STILL),
    FAINT: (48, STILL),
}
TWINS = {
    "DyingSword": (105, FORWARD),
    "BeingDeadSword": (106, DEAD),
    "FallingBackSword": (107, BACK),
    "BeingUnconsciousSword": (108, FAINT),
    "BeingDeadFallenBackSword": (109, FLAT),
}
ACTIONS = {
    **PRIMARY,
    **{name: (i, PRIMARY[base][1]) for name, (i, base) in TWINS.items()},
}
STATIONS = {"Left": 3.15, "Right": -3.15}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(data, count):
    """Translations in native pixels and local joint rotation vectors in degrees."""
    if set(data) != {"hips", "grip", "blade", "joints", "travel"} or set(
        data["joints"]
    ) != set(BONES):
        raise ValueError("Unexpected greatsword channels")
    channels = [data[k] for k in ("hips", "grip", "blade")]
    channels.extend(data["joints"][name] for name in BONES)
    matrix = np.asarray(channels, dtype=float)
    if matrix.shape != (3 + len(BONES), count, 3) or not np.isfinite(matrix).all():
        raise ValueError(f"Expected {count} finite poses for each greatsword channel")
    travel = np.asarray(data["travel"], dtype=float)
    if travel.shape != (count, 2) or not np.isfinite(travel).all():
        raise ValueError("Expected finite XZ travel for each pose")
    root = np.column_stack((travel[:, 0], np.zeros(count), travel[:, 1]))
    return np.concatenate((matrix.swapaxes(0, 1), root[:, None]), axis=1)


def grip_axis(actor, side):
    hand = actor.names[side + "Hand"]
    bind = orientation(actor.transforms()[hand])
    return np.linalg.solve(bind, frame(side)[:, 2])


def fit(actor, tracks, px, left):
    """Bring each palm center and finger tunnel onto its part of the grip."""
    world = world_matrices(actor, tracks)
    sword = world[:, actor.names["Sword"]]
    hilt = sword[:, :3, 3] * px
    axis = orientation(sword)[:, :, 1]
    for side, station in STATIONS.items():
        amount = left if side == "Left" else np.ones(len(world))
        fit_grip(actor, tracks, world, px, side, hilt + station * axis, axis, amount)


def fit_grip(
    actor, tracks, world, px, side, grip, axis, amount, *, approach=None, contact=None
):
    """Align the hand with the handle as the fingers close around it.

    An optional distance in sprite pixels places the handle in front of
    the palm. Measure the gap in the moving hand's own grip frame so the
    handle can enter between the thumb and fingers as the wrist turns.
    For a fingertip contact, specify all three offsets in that frame.
    """
    ids, anchors, bases, _ = arm(actor, side, world, px)
    links = apply(transpose(bases[:, :3]), np.diff(anchors, axis=1))
    marker = actor.nodes[actor.names[side + "Grasp"]].translation
    palm = np.broadcast_to(marker, (len(world), 1, 3)) * (px / 100)
    if approach is not None:
        hand = actor.names[side + "Hand"]
        bind = orientation(actor.transforms()[hand])
        opening = np.linalg.solve(bind, -frame(side)[:, 1])
        palm = palm + np.asarray(approach)[:, None, None] * opening
    if contact is not None:
        hand = actor.names[side + "Hand"]
        bind = orientation(actor.transforms()[hand])
        basis = np.linalg.solve(bind, frame(side))
        delta = np.broadcast_to(contact, (len(world), 3)) @ basis.T
        palm = palm + delta[:, None, :]
    offset = np.concatenate((links, palm), axis=1)
    target = grip - anchors[:, 0]
    moved = project(bases, offset, grip_axis(actor, side), target, axis, amount)
    for node, delta in corrections(ids, bases, moved):
        key = actor.nodes[node].name, "rotation"
        tracks[key] = (
            Rotation.from_quat(tracks[key]) * Rotation.from_rotvec(delta)
        ).as_quat()


def pose(actor, first, px, skin, v, *, left=None, setup=None):
    """Choose one shared floor for the body, the rigid blade and the camera."""
    n = len(v)
    tr = {
        k: np.repeat(a[:1], n, axis=0)
        for k, a in first.items()
        if k != (ORIGIN, "translation")
    }
    for j, key in enumerate(BONES, 3):
        tr[key, "rotation"] = rotations(actor, key, v[:, j])
    tr["Hips", "translation"] = v[:, 0] * (100 / px)
    tr["Sword", "translation"] = v[:, 1] / px
    tr["Sword", "rotation"] = Rotation.from_rotvec(v[:, 2], degrees=True).as_quat()
    if setup is not None:
        setup(tr)
    fit(actor, tr, px, np.ones(n) if left is None else left)
    level = floor(actor, world_matrices(actor, tr), px, skin)
    register(tr, level, px, travel=v[:, -1, [0, 2]])
    tr["Sword", "translation"] += tr[ORIGIN, "translation"]
    return tr


def motions(actor, first, px, data):
    if set(data) != {FORWARD, BACK, FLAT}:
        raise ValueError("Expected the two falls and the separate fatal resting pose")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    for name, hold, end in ((FORWARD, DEAD, 19), (BACK, FAINT, 15)):
        time = np.arange(2 * end + 1) / 2
        curve = CubicSpline(
            time,
            rows(data[name], len(time)),
            bc_type=("natural", "clamped"),
            extrapolate=False,
        )

        def evaluate(ticks, curve=curve):
            return pose(actor, first, px, skin, curve(ticks))

        t, tr = grounded(actor, px, skin, end, evaluate, ())
        paths[name] = t, tr
        paths[hold] = np.zeros(1), {k: a[-1:] for k, a in tr.items()}
    paths[FLAT] = np.zeros(1), pose(actor, first, px, skin, rows(data[FLAT], 1))
    return paths


def replace(doc, binary, sources, paths, twins, *, copied=slice(0)):
    """Retain the original clip order, native times and event metadata."""
    order = [c["name"] for c in doc["animations"]]
    doc["animations"] = [c for c in doc["animations"] if c["name"] not in sources]
    clips = {}
    for name, (ticks, tracks) in paths.items():
        times = ticks / 25
        closed = tracks
        if not sources[name][0]["loop"]:
            times = np.r_[times, sources[name][1][-1]]
            closed = {k: np.concatenate((a, a[-1:])) for k, a in tracks.items()}
        forest_stage.append(
            doc, binary, name, sources[name], times, closed, copied=copied
        )
        clips[name] = doc["animations"][-1]
    for name, (_, base) in twins.items():
        forest_stage.share(doc, name, sources[name], clips[base], sources[base])
    index = {name: i for i, name in enumerate(order)}
    doc["animations"].sort(key=lambda c: index[c["name"]])
    if order != [c["name"] for c in doc["animations"]]:
        raise ValueError("The output bank changed its action list")


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    _, first, _ = read_tracks(actor, clips[FORWARD])
    if ("LeftCurl1", "rotation") not in first or not np.all(
        first["Sword", "scale"] == 1
    ):
        raise ValueError(
            "Expected Soldier B with articulated fingers and a visible sword"
        )
    add_origin(doc)
    paths = motions(actor, first, prop_scale(actor, "Soldier B00"), controls())
    binary = bytearray(actor.data)
    replace(doc, binary, sources, paths, TWINS)
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

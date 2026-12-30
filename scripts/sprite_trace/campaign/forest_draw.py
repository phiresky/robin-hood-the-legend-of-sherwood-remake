"""Fit Robin's bow pickup, draw and change of aim to one sequence of poses.

The first seven poses belong to loading. The last two continue from level
aim to high aim. The reverse animations revisit the same poses on their own
clocks. Free-flight controls follow the hand and the arrow tip independently
until the shaft reaches the bow's rest.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation, RotationSpline

import forest_arrow as arrow
import forest_stance as stance
import forest_transfer as transfer
from carryfit import subset
from cast_export import export, game_keys
from forest_archery import HIGH, LEVEL, LOWER, RAISE, REST
from forest_bow_path import DEPTH, articulated
from forest_equip import STEPS
from forest_grasp import Arm
from forest_load import LOAD, ORDER
from forest_transfer import cubic, smooth
from guard_restore_ik import exp, unit
from guard_restore_playback import read_tracks
from halberd import prop_scale
from repair_cast import append_track, save, validate
from stock_playback import world_matrices

ORDERS = {**ORDER, RAISE: (6, 7, 8), LOWER: (8, 7, 6), LEVEL: (6,), HIGH: (8,)}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def arm_pose(keys, rows, phase):
    values = np.asarray(rows).reshape(len(keys), 4, 4)
    return np.stack(
        [
            RotationSpline(keys, Rotation.from_quat(r))(phase).as_matrix()
            for r in values.swapaxes(0, 1)
        ],
        axis=1,
    )


def guide(phase, data, center, bow):
    """Use pixel-space measurements while loose, then lock to the rest."""
    samples = np.asarray(data["flight"])
    times = samples[:, 0] / STEPS
    if times[0] != 1 or times[-1] != 4 or np.any(np.diff(times) <= 0):
        raise ValueError("Invalid arrow pickup clock")
    route = cubic(times, samples[:, 1:], np.clip(phase, 1, 4))
    nock = route[:, :3].copy()
    axis = unit(route[:, 3:6])
    length = route[:, 6].copy()
    drawn = phase >= 4
    t = phase[drawn]
    nock[drawn] = cubic(np.arange(4, 9), data["nocks"], t)
    # Let the index finger round the lower cord as the elbow comes up.
    near = smooth(t, 5, 5.42) * (1.0 - smooth(t, 5.75, 6))
    nock[drawn] += near[:, None] * [-0.30, 0.03, 0.08]
    axis[drawn] = unit(center[drawn] + bow[drawn] @ REST - nock[drawn])
    length[drawn] = arrow.LENGTH
    return nock, axis, np.minimum(length, arrow.LENGTH)


def shaft(tracks, px, phase, nock, direction, length, bow):
    # The wooden shaft becomes visible first. The metal point stays inside
    # until the arrow is long enough to clear the quiver mouth.
    visible = smooth(phase, 1, 1.12)
    full = smooth(phase, 2.337, 2.46)
    stretch, shift = arrow.emergence(length * (phase > 1), full)
    rotation = arrow.rotation(direction, bow[:, :, 1], np.searchsorted(phase, 4))
    radius = visible * arrow.RADIAL
    tracks[arrow.ARROW, "scale"] = np.column_stack((radius, stretch, radius))
    tracks[arrow.ARROW, "rotation"] = rotation.as_quat()
    distance = stretch * (arrow.SHAFT + arrow.TIP)
    tracks[arrow.ARROW, "translation"] = nock / px + distance[:, None] * direction
    tracks[arrow.POINT, "scale"] = np.repeat(full[:, None], 3, axis=1)
    tracks[arrow.POINT, "translation"] = np.column_stack((0 * shift, shift, 0 * shift))


def support(actor, world, px, tr, phase, data, hand, center, bow):
    chain = Arm(actor, world, "Left", px)
    seed = arm_pose(np.arange(9), data["left"], phase)
    hold_bow(chain, tr, seed, hand, center, bow)


def hold_bow(chain, tr, seed, hand, center, bow):
    """Keep the bow handle at the same place in the left palm as at handoff."""
    count = len(seed)
    offset = np.tile(np.r_[hand["offset"], 0.0], (count, 1))
    pose, marker = chain.fit(
        seed, center, bow[:, :, 1], offset, np.zeros_like(offset), np.ones(count)
    )
    signal = np.tile(hand["curl"], (count, 1))
    fingers = np.tile(hand["angles"][2], (count, 1))
    chain.write(tr, pose, marker, signal, fingers)


def pinch_frame(tr, direction, t, offset):
    """Build the finger frame from the nock and both cord directions."""
    top, bottom = [
        -Rotation.from_quat(tr[key, "rotation"]).as_matrix()[:, :, 1]
        for key in ("Top string", "Bottom string")
    ]
    y = -direction
    x = unit(np.cross(y, top - bottom))
    frame = np.stack((x, y, np.cross(x, y)), axis=2)
    roll = smooth(t, 4.35, 5.375) * (1.0 - smooth(t, 5.55, 6.65))
    refine = exp(np.deg2rad(roll[:, None] * [0.0, 1.0752, -2.8392]))
    local = Rotation.from_euler("xyz", offset, degrees=True).as_matrix()
    return frame @ refine @ local


def draw_hand(actor, world, px, tr, phase, data, hand, nock, direction):
    chain = Arm(actor, world, "Right", px)
    settings = np.asarray(data["pinch"])
    ready = smooth(phase, 0.55, 1)
    grip = smooth(phase, 0.68, 1)
    offset = ready[:, None] * settings[12:15]
    open_hand = np.asarray(hand["angles"][0])
    bends = open_hand + grip[:, None] * (settings[:12] - open_hand)
    draw = phase >= 4
    reach = np.asarray(data["reach"])
    seed = np.empty((len(world), 4, 3, 3))
    seed[~draw] = arm_pose(reach[:, 0] / STEPS, reach[:, 1:], phase[~draw])
    seed[draw] = arm_pose(np.arange(4, 9), data["draw"], phase[draw])
    palm = pinch_frame(tr, direction, phase, settings[15:])
    seed[draw, 3] = palm[draw] @ chain.frame.T
    pose, marker = chain.pin(seed, nock, offset, phase >= 1)
    chain.write(tr, pose, marker, grip[:, None] * hand["curl"], bends)


def sequence(actor, px, original, data, hands):
    phase = np.arange(8 * STEPS + 1) / STEPS
    tr = original.copy()
    world = world_matrices(actor, original)
    rows = np.asarray(data["bow"])
    if rows.shape != (9, 10) or (rows[:, 7:10] <= 0).any():
        raise ValueError("Invalid draw controls")
    curve = cubic(np.arange(9), rows, phase)
    center, scale = curve[:, :3], curve[:, 7:10]
    rotation = RotationSpline(np.arange(9), Rotation.from_quat(rows[:, 3:7]))(phase)
    bow = rotation.as_matrix() * scale[:, None]
    nock, axis, length = guide(phase, data, center, bow)
    chord = center - DEPTH * bow[:, :, 2]
    slack = (nock - chord) * smooth(phase, 3.78, 4)[:, None]
    transfer.rig_bow(tr, px, center, rotation, scale, slack)
    for cord in ("Top string", "Bottom string"):
        tr[cord, "scale"][:, [0, 2]] *= 0.45
    shaft(tr, px, phase, nock, axis, length, bow)
    support(actor, world, px, tr, phase, data, hands["Left"], center, bow)
    draw_hand(actor, world, px, tr, phase, data, hands["Right"], nock, axis)
    return tr


def indices(name):
    """Match both transition directions, including the skipped unload pose."""
    order = ORDERS[name]
    if len(order) == 1:
        return np.array([STEPS * order[0]])
    parts = np.arange((len(order) - 1) * STEPS + 1)
    return np.rint(
        np.interp(parts, np.arange(len(order)) * STEPS, order) * STEPS
    ).astype(int)


def source(actor, clips):
    tracks = []
    for name in (LOAD, RAISE):
        _, tr, _ = read_tracks(actor, clips[name])
        tracks.append(tr)
    first, last = tracks
    if first.keys() != last.keys():
        raise ValueError("Incompatible load and raise channels")
    return {k: np.concatenate((v[:-1], last[k][1:-1])) for k, v in first.items()}


def write(actor, doc, binary, clip, tr, equipment, *, visibility="LINEAR"):
    nodes = {**actor.names, **equipment}
    for (node, kind), values in tr.items():
        closed = np.concatenate((values, values[-1:]))
        values = validate(closed, kind, len(values), clip["extras"]["loop"])
        append_track(doc, binary, clip, (nodes[node], kind), values)
    for channel in clip["channels"]:
        target = channel["target"]
        if target["node"] == nodes[arrow.ARROW] and target["path"] == "scale":
            # Pickup reveals wood continuously. A flying arrow leaves on an event.
            clip["samplers"][channel["sampler"]]["interpolation"] = visibility


def fit(actor, doc, binary, px, data):
    clips = {c["name"]: c for c in doc["animations"]}
    for name, order in ORDERS.items():
        clip = clips[name]
        times, _, _ = read_tracks(actor, clip)
        expect = np.r_[np.arange(len(order)) * STEPS, len(times) - 1]
        if (
            len(times) != (len(order) - 1) * STEPS + 2
            or clip["extras"]["loop"]
            or not np.array_equal(game_keys(clip["extras"], times), expect)
        ):
            raise ValueError(f"Unexpected {name} clock")
    master = sequence(actor, px, source(actor, clips), data, transfer.controls())
    stance.align(actor, master, px, 9 + np.arange(8 * STEPS + 1) / STEPS, data["staff"])
    equipment = arrow.split(actor, doc, binary)
    for name in (transfer.IDLE, transfer.EQUIP, transfer.STOW):
        clip = clips[name]
        times, existing, _ = read_tracks(actor, clip)
        tr = {k: v[:-1].copy() for k, v in existing.items()}
        phase = np.arange(len(times) - 1) / STEPS
        if name == transfer.IDLE:
            phase.fill(0.0)
        elif name == transfer.STOW:
            phase = 8.0 - phase
        stance.align(actor, tr, px, phase, data["staff"])
        # Give the hidden child a single rest transform across the idle join.
        if (arrow.ARROW, "translation") in tr:
            if tr[arrow.ARROW, "scale"].any():
                raise ValueError(f"{name} already contains a visible arrow")
            tr[arrow.ARROW, "translation"] = np.zeros((len(phase), 3))
        for cord in ("Top string", "Bottom string"):
            tr[cord, "scale"][:, [0, 2]] *= 0.45
        write(actor, doc, binary, clip, tr, equipment)
    for name in ORDERS:
        selected = indices(name)
        tr = arrow.pivot({k: v[selected] for k, v in master.items()})
        write(actor, doc, binary, clips[name], tr, equipment)
    return master


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output for the draw")
    actor, doc = subset(src, tuple(ORDERS))
    check = next(c for c in doc["animations"] if c["name"] == transfer.EQUIP)
    if not articulated(read_tracks(actor, check)[1]):
        raise ValueError("Run forest_transfer before the draw")
    binary = bytearray(actor.data)
    fit(actor, doc, binary, prop_scale(actor, "RobinHood"), controls())
    pack(doc, binary, dst)


def pack(doc, binary, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / "draw.glb"
        save(staged, doc, binary)
        packed = Path(tmp) / "packed.glb"
        export(staged, packed)
        packed.replace(dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

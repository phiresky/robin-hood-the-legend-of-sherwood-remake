"""Animate Robin lifting his bow off his back and passing it between his hands.

Apply after forest_fingers. Both directions use one path in equip-frame
units. The ten sprite poses stay on their original clocks. Subframe controls
guide the wood, string, shoulders and wrists around the hat and quiver.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation, RotationSpline, Slerp

import forest_bow_path as path
from carryfit import subset
from cast_export import export, game_keys
from forest_equip import EQUIP, ORDER, STEPS, STOW
from forest_grasp import Arm
from forest_wait import IDLE
from guard_restore_ik import apply, exp, norm, turn, unit
from guard_restore_playback import insert, midpoint, read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import append_track, save, validate
from stock_playback import world_matrices


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def cubic(knots, data, phase):
    return CubicSpline(knots, data, bc_type="natural")(phase)


def smooth(phase, start, end):
    u = np.clip((phase - start) / (end - start), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def opening(side, phase, windows):
    """Time the approach, curl, release and clearance of each grasp.

    The hand first approaches through the open space between index and
    thumb. Fading the constraint outside that space leaves the elbow free.
    """
    distance = np.zeros(len(phase))
    grip = np.zeros(len(phase))
    ready = np.zeros(len(phase))
    active = np.zeros(len(phase), dtype=bool)
    for approach, departure in windows:
        lo, start, touch, close = approach
        release, clear, stop, hi = departure
        if not lo < start < touch < close < release < clear < stop < hi:
            raise ValueError(f"Incorrect {side} grip timing")
        inside = (phase >= start) & (phase <= stop)
        active |= inside
        ready += smooth(phase, lo, start) * (1.0 - smooth(phase, stop, hi))
        grip += smooth(phase, touch, close) * (1.0 - smooth(phase, release, clear))
        u = phase[inside]
        travel = np.maximum((touch - u) / (touch - start), (u - clear) / (stop - clear))
        distance[inside] = 12.0 * np.clip(travel, 0.0, 1.0) ** 1.25
    if np.any(ready > 1.0) or not np.array_equal(grip == 1.0, path.held(side, phase)):
        raise ValueError(f"Unexpected {side} contact interval")
    # Leave room to turn the palm over as it descends past the string.
    flip = (side == "Left") & (phase > 4.0) & (phase < 4.6)
    active &= ~(flip & (distance > 8.0))
    weight = active * smooth(phase=distance, start=np.where(flip, 8.05, 10.3), end=1.8)
    return ready, grip, distance, weight


def hand(actor, world, px, tracks, data, side, knots, phase, center, bow):
    angles = np.asarray(data["angles"])
    if angles.shape != (3, 12):
        raise ValueError("Expected relaxed, open and clamped finger angles")
    ready, grip, distance, weight = opening(side, phase, data["windows"])
    bends = np.column_stack((1.0 - ready, ready - grip, grip)) @ angles
    offset = ready[:, None] * np.r_[data["offset"], 0.0]
    angle = np.deg2rad(-68.0)
    aperture = distance[:, None] * np.array([np.cos(angle), np.sin(angle), 0.0])
    rotations = np.asarray(data["rotations"]).reshape(len(knots), 4, 4)
    seed = np.stack(
        [
            RotationSpline(knots, Rotation.from_quat(values))(phase).as_matrix()
            for values in rotations.swapaxes(0, 1)
        ],
        axis=1,
    )
    target = center + apply(bow, path.point(side, phase))
    tangent = apply(bow, path.axis(side, phase))
    chain = Arm(actor, world, side, px)
    pose, marker = chain.fit(seed, target, tangent, offset, aperture, weight)
    chain.write(tracks, pose, marker, grip[:, None] * data["curl"], bends)


def rig_bow(tracks, px, center, rotation, scale, slack):
    """Both cord halves start at the actual tips and meet at a common knot."""
    bow = rotation.as_matrix() * scale[:, None]
    tracks["Bow", "translation"] = center / px
    tracks["Bow", "rotation"] = rotation.as_quat()
    tracks["Bow", "scale"] = scale
    chord = center - path.DEPTH * bow[:, :, 2]
    for sign, node in ((1, "Top string"), (-1, "Bottom string")):
        tip = sign * path.HALF * bow[:, :, 1]
        delta = slack - tip
        y = unit(delta)
        x = unit(np.cross(y, bow[:, :, 0]))
        frame = np.stack((x, y, np.cross(x, y)), axis=2)
        tracks[node, "translation"] = (chord + tip) / px
        tracks[node, "rotation"] = Rotation.from_matrix(frame).as_quat()
        size = np.full(len(tip), 1.75)
        tracks[node, "scale"] = np.column_stack((size, norm(delta) / 63.0, size))
    return bow


def fit_bow(tracks, px, rows, knots, phase):
    # A row gives the handle position, rotation, scale and displacement of
    # the string midpoint from the straight chord. Distances use native pixels.
    rows = np.asarray(rows)
    if rows.shape != (len(knots), 13) or np.any(rows[:, 7:10] <= 0.0):
        raise ValueError("Invalid bow controls")
    curve = cubic(knots, rows, phase)
    rotation = RotationSpline(knots, Rotation.from_quat(rows[:, 3:7]))(phase)
    center = curve[:, :3]
    bow = rig_bow(tracks, px, center, rotation, curve[:, 7:10], curve[:, 10:])
    return center, bow


def mounts(actor, world, px, tracks, phase):
    """Fit the staff line and keep the case on its far side through the reach."""
    keys = [0, 2 * STEPS]
    select = phase < 2.0
    t = phase[select]
    shaft = world[:, actor.names["Staff"]]
    state = shaft[keys]
    origin = state[:, :3, 3] * px
    direction = state[:, :3, 1] / state[:, 1:2, 1]
    # The crossing of the y=40 plane is stable across all sixteen views.
    center = origin + (40.0 - origin[:, 1:2]) * direction
    ends = np.c_[center[:, [0, 2]], direction[:, [0, 2]]]
    start, stop = ends
    x, z, dx, dz = cubic(
        [0.0, 1.0, 2.0], [start, [1.61, -5.60, 0.535, -0.015], stop], t
    ).T
    h = shaft[select, 1, 3] * px
    axis = unit(np.column_stack((dx, np.ones_like(dx), dz)))
    adjust = exp(turn(unit(shaft[select, :3, 1]), axis))
    R = Rotation.from_quat(tracks["Staff", "rotation"][select])
    tracks["Staff", "rotation"][select] = (Rotation.from_matrix(adjust) * R).as_quat()
    tracks["Staff", "translation"][select] = (
        np.c_[x + (h - 40.0) * dx, h, z + (h - 40.0) * dz] / px
    )

    case = world[keys, actor.names["Quiver mount"]]
    rotation = unit(case[:, :3, :3].swapaxes(1, 2)).swapaxes(1, 2)
    slerp = Slerp([0.0, 2.0], Rotation.from_matrix(rotation))
    spine = world[select, actor.names["Spine"]]
    base = cubic([0.0, 2.0], case[:, :3, 3], t)
    local = np.linalg.solve(spine[:, :3, :3], (base - spine[:, :3, 3])[..., None])
    parent = unit(spine[:, :3, :3].swapaxes(1, 2))
    tracks["Quiver mount", "translation"][select] = local[..., 0]
    tracks["Quiver mount", "rotation"][select] = Rotation.from_matrix(
        parent @ slerp(t).as_matrix()
    ).as_quat()


def transfer(actor, px, original, data):
    n = 9 * STEPS + 1
    phase = np.arange(n) / STEPS
    knots = np.linspace(0.0, 9.0, 9 * data["knotsPerFrame"] + 1)
    world = world_matrices(actor, {k: v[:n] for k, v in original.items()})
    tracks = {
        key: original[key][:n].astype(float)
        for key in (
            ("Staff", "rotation"),
            ("Staff", "translation"),
            ("Quiver mount", "rotation"),
            ("Quiver mount", "translation"),
        )
    }
    mounts(actor, world, px, tracks, phase)
    center, bow = fit_bow(tracks, px, data["bow"], knots, phase)
    for side in ("Left", "Right"):
        if side + "CurlThumb2" not in actor.names:
            raise ValueError("Run forest_fingers before fitting the bow transfer")
        key = side + "Shoulder", "rotation"
        tracks[key] = original[key][:n]
        hand(actor, world, px, tracks, data[side], side, knots, phase, center, bow)
    return tracks


def replace(actor, doc, binary, clip, tracks):
    for (node, kind), values in tracks.items():
        n = len(values)
        closed = np.concatenate((values, values[-1:]))
        values = validate(closed, kind, n, clip["extras"]["loop"])
        append_track(doc, binary, clip, (actor.names[node], kind), values)


def resting(actor, doc, binary, clip, px, data, master):
    """Keep the bow on the back through idle and into the first lift."""
    times, original, modes = read_tracks(actor, clip)
    if (
        len(times) != 13
        or not clip["extras"]["loop"]
        or not np.array_equal(game_keys(clip["extras"], times), np.arange(13))
    ):
        raise ValueError("Expected twelve idle frames followed by a loop key")
    rows = np.asarray(data["idle"])
    if rows.shape != (13, 13) or np.any(rows[:, 7:10] <= 0):
        raise ValueError("Invalid stowed bow controls")
    if not np.allclose(rows[[0, -1]], data["bow"][0], atol=1e-6):
        raise ValueError("The resting bow must match the initial lift")
    refined = times
    tracks = original.copy()
    # A rotating bow moves its tips along arcs. Recompute the cord at the
    # quarter intervals to keep its linear playback on those arcs.
    for _ in range(2):
        mask = np.ones(len(refined) - 1, bool)
        refined = insert(refined, midpoint(refined, False, "LINEAR"), mask)
        for key, v in tracks.items():
            tracks[key] = insert(v, midpoint(v, key[1] == "rotation", modes[key]), mask)
        extra = midpoint(rows, False, "LINEAR")
        extra[:, 3:7] = midpoint(rows[:, 3:7], True, "LINEAR")
        rows = insert(rows, extra, mask)
    rig_bow(
        tracks,
        px,
        rows[:, :3],
        Rotation.from_quat(rows[:, 3:7]),
        rows[:, 7:10],
        rows[:, 10:],
    )
    for side in path.SIDES:
        key = side + "Grasp", "translation"
        tracks[key] = np.tile(master[key][0], (len(refined), 1))
    for key, values in tracks.items():
        tracks[key] = validate(values, key[1], len(refined) - 1, True)
    write_tracks(actor, doc, binary, clip, times, original, refined, tracks)


def fit(actor, doc, binary, px, data):
    clips = {c["name"]: c for c in doc["animations"]}
    for name, order in ORDER.items():
        clip = clips[name]
        times, existing, _ = read_tracks(actor, clip)
        expect = np.r_[np.arange(len(order)) * STEPS, len(times) - 1]
        if (
            len(times) != STEPS * (len(order) - 1) + 2
            or clip["extras"]["loop"]
            or not np.array_equal(game_keys(clip["extras"], times), expect)
        ):
            raise ValueError(f"Unexpected {name} clock")
        if name == EQUIP:
            master = transfer(actor, px, existing, data)
    for name in (EQUIP, STOW):
        indices = np.arange(
            ORDER[name].start * STEPS,
            ORDER[name][-1] * STEPS + ORDER[name].step,
            ORDER[name].step,
        )
        replace(
            actor,
            doc,
            binary,
            clips[name],
            {key: v[indices] for key, v in master.items()},
        )

    resting(actor, doc, binary, clips[IDLE], px, data, master)
    return master


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output for the bow transfer")
    actor, doc = subset(src, (EQUIP, STOW, IDLE))
    binary = bytearray(actor.data)
    fit(actor, doc, binary, prop_scale(actor, "RobinHood"), controls())
    dst.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / "transfer.glb"
        save(staged, doc, binary)
        packed = Path(tmp) / "packed.glb"
        export(staged, packed)
        packed.replace(dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

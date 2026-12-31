"""Fit the folded hiding pose and the stand-up motion under the leaf cover."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation

import forest_stage
from forest_combat import checked
from forest_draw import pack
from forest_pack import BOW, attach
from forest_wait import IDLE
from guard_restore_ik import exp, transpose, turn, unit
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from john_combat import blend
from john_gait import JOINTS, SIDES
from leg_posture import orientation
from skin import skin_batch, skin_rows
from sprite_clock import game_keys
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices

HIDDEN = "WaitingHidden"
RISE = "TransitionWaitingHiddenWaitingUpright"
TICKS = np.array([0, 1, 3, 5, 7])
END = 8


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def check_clocks(hidden, rise):
    if (hidden["actionId"], hidden["actionDone"], hidden["loop"], hidden["frames"]) != (
        136,
        0,
        True,
        [[1, 0, 0]],
    ):
        raise ValueError(f"Unexpected {HIDDEN} clock")
    if (rise["actionId"], rise["actionDone"], rise["loop"], rise["frames"]) != (
        137,
        3,
        False,
        [[0, 0, 0], [1, 0, 0], [1, 0, 159], [1, 0, 0], [0, 0, 150]],
    ):
        raise ValueError(f"Unexpected {RISE} clock")


def timing(data):
    """Spread the fast torso turn over the whole first tick."""
    ticks = np.r_[np.arange(48) / 48, np.arange(24, 7 * 24 + 1) / 24]
    phase = checked(data["rise"], (33,))
    if phase[0] != 0 or phase[-1] != 1 or not np.all(np.diff(phase) > 0):
        raise ValueError("Invalid stand-up phase")
    warp = PchipInterpolator(
        np.r_[phase, 1.22, 1.67, 2.25, 3, 7],
        np.r_[np.arange(33) / 32, 1.345, 1.72, 2.25, 3, 7],
    )
    return ticks, warp(ticks)


def upper(source, idle, original, t, data, px):
    """Start with the unarmed rise and join the exact standing pose."""
    tracks = {}
    for key, rest in idle.items():
        if key[0] in BOW:
            continue
        if key in source:
            knots = source[key][:-1].astype(float)
        else:
            knots = np.tile(rest[0], (len(original), 1)).astype(float)
            if key[0] == ORIGIN:
                knots[:] = 0
        knots[-1] = rest[0]
        if key[1] == "rotation":
            end = Rotation.from_quat(knots[-1])
            v = (end.inv() * Rotation.from_quat(knots)).as_rotvec()
            q = end * Rotation.from_rotvec(blend(original, v, 0.56, t))
            tracks[key] = q.as_quat()
        else:
            tracks[key] = blend(original, knots, 0.47, t)
    # The supporting fingertips meet the ground before the arms lift.
    up = 0.098 * np.maximum(0, 1 - t) ** 2 / px
    for node in ("Hips", ORIGIN, "Staff"):
        tracks[node, "translation"][:, 1] += up * (100 if node == "Hips" else 1)

    if data["joints"].keys() != set(JOINTS):
        raise ValueError("Unexpected stand-up joints")
    for node, deltas in data["joints"].items():
        key = node, "rotation"
        v = blend(TICKS, checked(deltas, (5, 3)), 0.33, t)
        q = Rotation.from_quat(tracks[key]) * Rotation.from_rotvec(v, degrees=True)
        tracks[key] = q.as_quat()
    # Sweep the left forearm around the raised knee before drawing it in.
    left = curve(data["left"], 12, t)
    for part, v in zip(
        ("Shoulder", "Arm", "ForeArm", "Hand"), np.split(left, 4, axis=1), strict=True
    ):
        key = "Left" + part, "rotation"
        q = Rotation.from_quat(tracks[key]) * Rotation.from_rotvec(v, degrees=True)
        tracks[key] = q.as_quat()
    tracks[ORIGIN, "translation"] += (
        blend(TICKS, checked(data["origin"], (5, 3)), 0.33, t) / px
    )
    return tracks


def curve(rows, columns, t):
    x = checked(rows, (len(rows), columns + 1))
    if (
        len(x) < 2
        or x[0, 0] != 0
        or x[-1, 0] != TICKS[-1]
        or not np.all(np.diff(x[:, 0]) > 0)
    ):
        raise ValueError("Invalid stand-up control times")
    return CubicSpline(x[:, 0], x[:, 1:], bc_type="clamped")(t)


def equipment(actor, tracks, data, shape, px, t):
    chest = world_matrices(actor, tracks)[:, actor.names["Spine"]]
    attach(tracks, chest, px, shape, curve(data["bow"], 9, t))
    shaft = blend(TICKS, checked(data["shaft"], (5, 6)), 0.33, t)
    # Keep the staff between the torso and the case as the spine unfolds.
    socket = curve(data["socket"], 6, t)
    spine = Rotation.from_matrix(orientation(chest))
    delta = shaft[:, :3] + spine.apply(socket[:, :3])
    tracks["Staff", "translation"] += delta / px
    key = "Staff", "rotation"
    aim = Rotation.from_rotvec(shaft[:, 3:], degrees=True)
    roll = Rotation.from_rotvec(socket[:, 3:] / 35)
    tracks[key] = (
        spine * roll * spine.inv() * aim * Rotation.from_quat(tracks[key])
    ).as_quat()


def stride(side, t, foot, bind, px):
    """Anchor one boot while the other moves under the torso."""
    rot = orientation(foot) @ orientation(bind).T
    euler = Rotation.from_matrix(rot).as_euler("yxz", degrees=True)
    finish = [*(foot[:3, 3] * px), *euler, 0]
    if side == "Left":
        start = [6.86, 5.4, 10.96, 9.0, -3.85, -0.54, 0.0]
        step = [6.94, 6.82, 7.19, 7.0, 1.3, 1.1, 1.33]
        times = [0, 3.025, 4.73, 6.91, 7]
    else:
        start = [-5.86, 9.78, -9.41, -18.0, 64.3, 15.7, 0.0]
        step = [-6.74, 7.66, -5.69, -21.0, 31.0, 6.0, 0.94]
        times = [0, 0.04, 1.24, 2.88, 7]
    values = blend(times, [start, start, step, finish, finish], 0, t)
    return (
        values[:, :3].copy(),
        Rotation.from_euler("yxz", values[:, 3:6], degrees=True).as_matrix(),
        values[:, 6],
    )


def plant(actor, tracks, idle, px, t):
    world = world_matrices(actor, tracks)
    base = world_matrices(actor, {key: values[:1] for key, values in idle.items()})[0]
    bind = actor.transforms()
    dominant = np.asarray(actor.ids)[
        actor.j[np.arange(len(actor.v)), np.argmax(actor.w, axis=1)]
    ]
    for side in SIDES:
        ids = [actor.names[side + name] for name in ("UpLeg", "Leg", "Foot")]
        foot = ids[2]
        boot = np.isin(dominant, [foot, actor.names[side + "ToeBase"]])
        rows = skin_rows(actor, np.flatnonzero(boot))
        ankle, frame, lift = stride(side, t, base[foot], bind[foot], px)
        prior = orientation(world[:, ids])
        h, k, f = (world[:, ids][:, :, :3, 3] * px).swapaxes(0, 1)
        a, b = np.linalg.norm(k[0] - h[0]), np.linalg.norm(f[0] - k[0])
        for _ in range(8):
            axis = unit(ankle - h)
            d = np.linalg.norm(ankle - h, axis=1)
            if np.any((d >= a + b) | (d <= abs(a - b))):
                raise ValueError(f"Unreachable {side} boot")
            u = (a * a - b * b + d * d) / (2 * d)
            pole = unit((k - h) - axis * np.sum(axis * (k - h), axis=1)[:, None])
            knee = h + axis * u[:, None] + pole * np.sqrt(a * a - u * u)[:, None]
            # Preserve the old twist as the rear shin swings from horizontal
            # to vertical. A fixed horizontal pole can flip in this pose.
            thigh = exp(turn(unit(k - h), unit(knee - h))) @ prior[:, 0]
            shin = exp(turn(unit(f - k), unit(ankle - knee))) @ prior[:, 1]
            parent = orientation(world[:, actor.names["Hips"]])
            for node, rot in zip(
                ids, (thigh, shin, frame @ orientation(bind[foot])), strict=True
            ):
                key = actor.nodes[node].name, "rotation"
                tracks[key] = Rotation.from_matrix(transpose(parent) @ rot).as_quat()
                parent = rot
            moved = world_matrices(actor, tracks)[:, actor.ids] @ actor.inv
            gap = skin_batch(rows, moved)[:, :, 1].min(axis=1) * px - lift
            if np.max(np.abs(gap)) < 1e-6:
                break
            ankle[:, 1] -= gap
        else:
            raise ValueError(f"Unstable {side} contact")


def motion(actor, times, source, idle, data):
    original = times[:-1] * 25
    if len(original) != 17 or not np.allclose(original, np.r_[0:1:0.25, 1:7.01:0.5]):
        raise ValueError("Expected the smooth forest stand-up motion")
    px = prop_scale(actor, "RobinHood")
    ticks, t = timing(data)
    tracks = upper(source, idle, original, t, data, px)
    plant(actor, tracks, idle, px, t)
    equipment(actor, tracks, data, idle["Bow", "scale"][0], px, t)
    for key, v in tracks.items():
        v[-1] = idle[key][0]
        tracks[key] = np.concatenate((v, v[-1:]))
    return (np.r_[ticks, END] / 25).astype("<f4"), tracks


def build(src, bank, dst):
    actor, doc, clips, actions = forest_stage.prepare(src, bank, dst, [HIDDEN])
    rise = clips[RISE]
    check_clocks(actions[HIDDEN][0], rise["extras"])
    times, original, mode = read_tracks(actor, rise)
    _, idle, _ = read_tracks(actor, clips[IDLE])
    if set(mode.values()) != {"LINEAR"} or not original.keys() <= idle.keys():
        raise ValueError("Unexpected stand-up tracks")
    out, tr = motion(actor, times, original, idle, controls())
    for clock in (times, out):
        keys = game_keys(rise["extras"], clock)
        if not np.array_equal(clock[keys], (np.r_[TICKS, END] / 25).astype("<f4")):
            raise ValueError("The stand-up motion lost a native key")
    binary = bytearray(actor.data)
    tracks = {
        key: forest_stage.samples(v, key[1], len(out), [-2, -1])
        for key, v in tr.items()
    }
    write_tracks(actor, doc, binary, rise, times, original, out, tracks)
    # The loop retains the folded body for the 3D viewer. The game draws
    # the existing foliage for this action in the sprite pack.
    hold = {key: v[[0, 0]] for key, v in tracks.items()}
    forest_stage.append(
        doc, binary, HIDDEN, actions[HIDDEN], actions[HIDDEN][1], hold, copied=[0, 1]
    )
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("bank", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

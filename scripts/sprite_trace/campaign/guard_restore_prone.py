"""Settle the restored guards onto the ground with their polearms.

Run on the smooth banks after guard_restore_pole and foot_heading. Each of the
two forward falls holds its own last key on the ground. The two backward deaths
share a distinct pose, independent of the recoverable knockdown and stand-up.
"""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_ik import exp, transpose, turn, unit
from guard_restore_playback import read_tracks, refine, write_tracks
from guard_restore_pole import ORIENTATION, POSITION, SCALE
from guard_restore_prone_ik import project, reach, stations
from guard_restore_release import guide
from guard_restore_stop import ARM, native_times
from halberd import prop_scale
from hand_intersections import HandSurfaces
from repair_cast import append_track, save, validate
from scipy.spatial.transform import Rotation, Slerp
from stock_playback import world_matrices

SIDES = ("Left", "Right")
FALL = [0, 0.12, 0.20, 0.36, 0.48, 0.56, 0.64, 0.76]

# All positions use the actor's native pixel coordinates, Y up. Halberd
# control points skirt the knees during the release. Both arms extend
# separately to their observed palm centers in the last three sprite poses.
HALBERD = [
    (0.12, [5.64, 30.54, 12.37], [0.271, 0.922, 0.267]),
    (0.20, [5.19, 24.07, 19.56], [0.23, 0.734, 0.639]),
    (0.36, [6.23, 27.50, 18.05], [0.197, 0.827, 0.527]),
    (0.48, [6.83, 26.43, 18.06], [0.23, 0.824, 0.518]),
    (0.50, [6.58, 22.61, 19.86], [0.177, 0.717, 0.674]),
    (0.52, [6.03, 14.98, 20.33], [0.205, 0.493, 0.845]),
    (0.53, [5.46, 11.3, 18.02], [0.198, 0.38, 0.903]),
    (0.54, [4.19, 7.56, 13.3], [0.225, 0.26, 0.939]),
    (0.56, [1.96, 2.47, 8.73], [0.139, 0.102, 0.985]),
    (0.62, [4.67, -1.11, 3.15], [0.127, 0.075, 0.989]),
    (0.64, [4.94, -1.88, 1.55], [0.17, 0.078, 0.982]),
    (0.76, [5.54, -2.89, 1.08], [0.208, 0.038, 0.977]),
]
PALMS = {
    "Left": (
        [[13.5, 13.2, 9.8], [12, 2.3, 12.7], [11.7, -0.4, 8.5]],
        [[14, 12, 15], [17, 1.9, 22.5], [20.5, -0.4, 16.5]],
    ),
    "Right": (
        [[-11.6, 13.8, 12.3], [-12.6, 3, 11.8], [-12.5, -0.4, 10.4]],
        [[-7.5, 5, 6.5], [-12.7, 1.45, -0.2], [-13.0, -0.4, -1.2]],
    ),
}

# The spear stays in both fists. Each sample has the shaft origin, its
# direction, then the left and right grips. Each grip gives a station along
# the shaft, elbow guide, wrist roll and elbow swivel in degrees.
SPEAR_TIMES = [0, 0.06, 0.12, 0.20, 0.36, 0.48, 0.49, 0.52, 0.56, 0.60, 0.64, 0.76]
SPEAR = [
    (
        [-0.15, 24.25, 10.1],
        [0.42, 0.907, 0.017],
        [(9.3, [8.6, 26.8, 1.3], -76, -4), (-0.75, [-10.8, 26.5, 3], 48, -7)],
    ),
    (
        [2.26, 25.96, 8.45],
        [0.179, 0.98, -0.105],
        [(3.7, [8.6, 26.2, 1.3], -66, -4), (-4.3, [-10.8, 24.5, 2], 55, -11)],
    ),
    (
        [3.57, 25.68, 9.79],
        [0.214, 0.97, 0.071],
        [(-1.65, [8.6, 21.2, 1.3], -65, -4), (-7, [-10.8, 19.5, 2], 54, -11)],
    ),
    (
        [3.54, 25.52, 9.45],
        [0.25, 0.965, 0.032],
        [(-0.95, [8.6, 21.2, 1.3], -68, -4), (-6.7, [-10.8, 19.5, 2], 54, -11)],
    ),
    (
        [3.4, 25.27, 9.23],
        [0.294, 0.957, -0.004],
        [(-0.48, [8.6, 20.2, 1.3], -68, -4), (-7.3, [-10.8, 19.5, 2], 54, -11)],
    ),
    (
        [5.43, 25.01, 14.25],
        [0.234, 0.951, 0.195],
        [(-0.5, [9.1, 20.2, 3], -63, 0), (-7.1, [-9.5, 19, 4], 58, -12)],
    ),
    (
        [0.04, 19.5, 20.6],
        [-0.025, 0.747, 0.67],
        [(-1.9, [9, 15, 7], -46, 8), (-7.3, [-8.5, 15, 7], 66, 0)],
    ),
    (
        [-1.27, 6.35, 10.65],
        [-0.24, 0.352, 0.905],
        [(3.2, [9.3, 12.1, 6], -62, 23), (-2.2, [-9.5, 12, 6], 78, 0)],
    ),
    (
        [-0.68, 0.10, 4.2],
        [-0.28, 0.146, 0.94],
        [(7.7, [9.3, 7.8, 6], -79, 18), (3.1, [-8.6, 8.8, 7.3], 84, -4)],
    ),
    (
        [2.8, -1.88, -1],
        [-0.37, 0.033, 0.93],
        [(12, [8.8, 3.8, 7.3], -100, 8), (7.7, [-8.3, 4.3, 8], 79, -10)],
    ),
    (
        [3.15, -3.26, 0.9],
        [-0.342, 0.024, 0.94],
        [(13.45, [10, 1.2, 6.8], -80, 8), (9.05, [-11.3, 1.5, 9.4], 100, -22)],
    ),
]


def indices(times, reference):
    result = np.argmin(abs(times[:, None] - np.asarray(reference)), axis=0)
    if not np.allclose(times[result], reference, atol=0.00001):
        raise ValueError(
            "Missing guard fall keys. Use the smooth bank before resampling"
        )
    return result


def world_turn(actor, tracks, node, degrees, amount):
    world = world_matrices(actor, tracks)
    basis = world[:, actor.names[node], :3, :3]
    basis /= np.linalg.norm(basis, axis=1, keepdims=True)
    offset = exp(np.deg2rad(degrees) * amount[:, None])
    local = Rotation.from_matrix(transpose(basis) @ offset @ basis)
    key = node, "rotation"
    tracks[key] = (Rotation.from_quat(tracks[key]) * local).as_quat().astype("f")


def interpolate(values, times, keys, rotation):
    region = slice(keys[0], keys[-1] + 1)
    if rotation:
        curve = Slerp(times[keys], Rotation.from_quat(values[keys]))
        values[region] = curve(times[region]).as_quat()
    else:
        for x in values.T:
            x[region] = np.interp(times[region], times[keys], x[keys])


def place(tracks, keys, centers, axes, px):
    """Align the longitudinal axis and preserve roll about the pole."""
    old = Rotation.from_quat(tracks[ORIENTATION][keys]).as_matrix()
    align = exp(turn(old[:, :, 1], unit(np.asarray(axes))))
    tracks[ORIENTATION][keys] = Rotation.from_matrix(align @ old).as_quat()
    tracks[POSITION][keys] = np.asarray(centers) / px


def release(actor, px, original, times, upright):
    tracks = {k: v.copy() for k, v in original.items()}
    if upright:
        first = (0, [2.65, 29.01, 11.13], [0.469, 0.874, -0.109])
        # Roll off the shoulder as the body turns past the halberd.
        amount = np.interp(times, [0, 0.06, 0.12], [1, 0.55, 0])
        world_turn(actor, tracks, "neck", [0, 0, 29], amount)
        world_turn(actor, tracks, "Head", [0, 0, 13], amount)
    else:
        first = (0, [8.42, 35.85, 8.99], [0.51, 0.713, -0.481])
    stamps, centers, directions = zip(first, *HALBERD)
    controls = indices(times, stamps)
    place(tracks, controls, centers, directions, px)
    for key in (POSITION, ORIENTATION):
        interpolate(tracks[key], times, controls, key == ORIENTATION)
    tracks[POSITION][:, 0] += (
        np.interp(times, [0, 0.06, 0.09, 0.12], [0, 1.05, 1.28, 0]) / px
    )

    last, ground, flat, end = indices(times, FALL[4:])
    held = np.arange(last + 1)
    world = world_matrices(actor, original)[held]
    for side in SIDES:
        station = stations(actor, side, world, px)
        if side == "Left":
            station += np.interp(times[held], [0, 0.12, 0.20, 0.48], [0, -1.1, 0, 0])
        else:
            station += np.interp(times[held], [0.28, 0.36, 0.48], [0, 0.3, 1.6])
        project(actor, tracks, held, side, px, station)
        guides, palms = PALMS[side]
        reach(actor, tracks, [ground, flat, end], side, px, guides, palms=palms)
        for name in ARM:
            interpolate(
                tracks[side + name, "rotation"], times, [last, ground, flat, end], True
            )
    # Keep the existing curl timing and clear the thumb as the shaft falls.
    return guide(actor, "Guard A", px, tracks, HandSurfaces(actor), False)


def settle(actor, px, original, times, upright, rest):
    tracks = {k: v.copy() for k, v in original.items()}
    controls = indices(times, SPEAR_TIMES)
    amount = np.interp(
        times,
        SPEAR_TIMES,
        [0.85 if upright else 0, 0.95, 0.48, 0.35, 0.4, 0.32, 0.5, 0.2, 0, 0, 0, 0],
    )
    world_turn(actor, tracks, "neck", [0, -20, 8], amount)
    world_turn(actor, tracks, "Head", [0, -5, 2], amount)
    poses = SPEAR.copy()
    if upright:
        reach(actor, tracks, [0], "Left", px, [8.6, 29, 1.3], grip=(8.4, -66, -4))
        poses[0] = (
            [0.9, 24.9, 9.69],
            [0.337, 0.936, -0.086],
            [(7.35, [8.6, 26.8, 1.3], -68, -4), (-1.35, [-10.8, 26.5, 3], 48, -7)],
        )

    # Ease the last body correction in over the final interval. Support the
    # chest on the hands while retaining the head's world-space orientation.
    start, end = controls[-2:]
    phase = np.clip((times - times[start]) / (times[end] - times[start]), 0, 1)
    for key, v in rest.items():
        values = tracks[key]
        if key[1] == "rotation":
            delta = Rotation.from_quat(values[end]).inv() * Rotation.from_quat(v[0])
            values[:] = (
                Rotation.from_quat(values)
                * Rotation.from_rotvec(delta.as_rotvec() * phase[:, None])
            ).as_quat()
        else:
            values += (v[0] - values[end]) * phase[:, None]
    world_turn(actor, tracks, "Spine02", [-3.5, 0, 0], phase)
    world_turn(actor, tracks, "neck", [3.5, 0, 0], phase)

    centers, directions, grips = zip(*poses)
    place(tracks, controls[1:], centers, directions, px)
    for i, params in zip(controls[1:], grips):
        for side, (station, target, roll, swivel) in zip(SIDES, params):
            reach(actor, tracks, [i], side, px, target, grip=(station, roll, swivel))
    for (name, kind), v in tracks.items():
        if name == "Pole" or name.endswith(ARM):
            interpolate(v, times, controls, kind == "rotation")

    # Re-project the interpolated grips so the fingers stay on the shaft.
    world = world_matrices(actor, tracks)[controls]
    moving = np.arange(1, end)
    for side in SIDES:
        station = stations(actor, side, world, px)
        project(
            actor,
            tracks,
            moving,
            side,
            px,
            np.interp(times[moving], times[controls], station),
        )
    return tracks


def face_up(actor, px, bank, pose, donor):
    """Match the separate supine pose with one hand still around the wood."""
    tracks = {k: v.copy() for k, v in pose.items()}
    keys = np.arange(len(next(iter(tracks.values()))))
    if bank == "Guard A":
        side = "Right"
        center, direction, station = [-1.5, 9.84, -3.84], [-0.086, -0.132, -0.987], 2.1
        for node, angle in (("neck", [-19.7, -3, -28.5]), ("Head", [-14.2, -5.7, -13])):
            v = tracks[node, "rotation"]
            v[:] = (
                Rotation.from_quat(v) * Rotation.from_rotvec(np.deg2rad(angle))
            ).as_quat()
    else:
        side = "Left"
        center, direction, station = [12.7, 5, 6.6], [-0.473, 0.151, -0.871], 9.5
        for key in (POSITION, ORIENTATION, SCALE):
            tracks[key] = np.repeat(donor[key][-1:], len(keys), axis=0)
    for (name, kind), v in donor.items():
        if name.startswith(side + "Curl") or name == side + "Grasp":
            tracks[name, kind] = np.repeat(v[-1:], len(keys), axis=0)
    place(tracks, keys, [center], [direction], px)
    project(actor, tracks, keys, side, px, station, lock_only=False)
    return tracks


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Use a separate output file")
    actor, doc = subset(path, ())
    bank = path.stem.removesuffix("00")
    if bank not in ("Guard A", "Guard B") or "RightCurlThumb1" not in actor.names:
        raise ValueError("Expected a restored guard")
    if any(actor.names["Pole"] in n.get("children", []) for n in doc["nodes"]):
        raise ValueError("Pole tracks must be in world coordinates")
    px = prop_scale(actor, bank + "00")
    data = bytearray(actor.data)
    clips = {c["name"]: c for c in doc["animations"]}

    def read(name):
        return read_tracks(actor, clips[name])[1]

    rest = read("BeingDeadSword")
    back = face_up(
        actor, px, bank, read("BeingDeadFallenBackSword"), read("BeingUnconsciousSword")
    )
    terminal = {"BeingDeadFallenBack": back, "BeingDeadFallenBackSword": back}
    added = 0
    for name, target in (
        ("DyingUpright", "BeingDead"),
        ("DyingSword", "BeingDeadSword"),
    ):
        clip = clips[name]
        times, old, interpolation = read_tracks(actor, clip)
        if not np.allclose(native_times(clip), FALL) or clip["extras"]["loop"]:
            raise ValueError(f"Unexpected fall timing in {name}")
        upright = name == "DyingUpright"
        if bank == "Guard A":
            tracks = release(actor, px, old, times, upright)
        else:
            tracks = settle(actor, px, old, times, upright, rest)
        for key, values in tracks.items():
            tracks[key] = validate(values, key[1], len(times) - 1, False)
        refined, tracks = refine(actor, bank, px, tracks, interpolation, times)
        added += write_tracks(actor, doc, data, clip, times, old, refined, tracks)
        terminal[target] = tracks
    for name, tracks in terminal.items():
        clip = clips[name]
        times, original, _ = read_tracks(actor, clip)
        if len(clip["extras"]["frames"]) != 1 or original.keys() - tracks.keys():
            raise ValueError(f"Unexpected resting pose in {name}")
        for (node, kind), v in tracks.items():
            values = np.repeat(v[-1:], len(times), axis=0)
            append_track(doc, data, clip, (actor.names[node], kind), values)
    save(output, doc, data)
    return added


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(args.path.name, build(args.path, args.output), "additional playback keys")

"""Plant restored guard polearms on the ground without moving the hands.

Run after guard_restore_playback, before exporting native samples. Keep each
weapon rigid, its axis and rotation unchanged. The butt fits the lower grip
during strikes. As it meets the ground, the shaft slips through that grip.
"""

import argparse
from pathlib import Path

import numpy as np
from carryfit import subset
from guard_restore_playback import insert, midpoint, read_tracks, write_tracks
from guard_restore_pole_mesh import BEVEL, BUTT, geometry
from halberd import prop_scale
from hood_fit import prop_primitive
from repair_cast import save
from scipy.spatial.transform import Rotation

POSITION = ("Pole", "translation")
ORIENTATION = ("Pole", "rotation")
SCALE = ("Pole", "scale")


def ramp(x):
    t = np.clip(x, 0, 1)
    return t * t * (3 - 2 * t)


def slide(bank, action, px, tracks):
    """Return shaft axes and displacements in native pixels."""
    axis = Rotation.from_quat(tracks[ORIENTATION]).as_matrix()[:, :, 1]
    center = tracks[POSITION][:, 1] * px
    # At a tilt, the shoulder of the bevel may sit lower than the sole.
    radius = np.linalg.norm(axis[:, [0, 2]], axis=1)
    low = np.minimum.reduce(
        [y * axis[:, 1] - r * radius for y, r in (BUTT[bank], BEVEL[bank])]
    )
    height = center + low * tracks[SCALE][:, 1]
    # Ease in at first contact. The pose ceases to be a planted stance
    # as a dropped weapon turns horizontal or leaves a ladder landing.
    depth = np.where(height < -0.3, -height, np.maximum(0.3 - height, 0) ** 2 / 1.2)
    weight = ramp((axis[:, 1] - 0.22) / 0.42) * ramp((tracks[SCALE][:, 1] - 0.25) / 0.4)
    if "Ladder" in action:
        if not action.startswith("Transition"):
            weight[:] = 0
        else:
            weight *= ramp((center - 14) / 9)
    distance = np.minimum(depth / axis[:, 1].clip(min=0.25), 6.2) * weight
    return axis, distance[:, None] * axis


def plant(bank, action, px, original, times, interpolation):
    if POSITION not in original:
        return times, original
    tracks = original
    for _ in range(8):
        _, shift = slide(bank, action, px, tracks)
        # Interpolating two different slides along rotating axes can push
        # the handle sideways through the fingers between the authored keys.
        half = {
            key: midpoint(tracks[key], key == ORIENTATION, interpolation[key])
            for key in (POSITION, ORIENTATION, SCALE)
        }
        axis, exact = slide(bank, action, px, half)
        error = (shift[1:] + shift[:-1]) * 0.5 - exact
        side = np.linalg.norm(np.cross(error, axis), axis=1)
        selected = (side > 0.005) | (np.linalg.norm(error, axis=1) > 0.05)
        if not selected.any():
            if np.any(shift):
                tracks = dict(tracks)
                tracks[POSITION] = (tracks[POSITION] + shift / px).astype("<f4")
            return times, tracks
        times = insert(times, (times[1:] + times[:-1]) * 0.5, selected)
        if np.any(np.diff(times) <= 0):
            raise ValueError(f"{action} clock precision exhausted")
        tracks = {
            key: insert(
                values,
                midpoint(values, key[1] == "rotation", interpolation[key]),
                selected,
            )
            for key, values in tracks.items()
        }
    raise ValueError(f"{action} pole sliding did not converge")


def build(path, output):
    if path.resolve() == output.resolve():
        raise ValueError("Use a separate output file")
    bank = path.stem.removesuffix("00")
    actor, doc = subset(path, ())
    if bank not in BUTT or "RightCurlThumb1" not in actor.names:
        raise ValueError("Expected a restored guard")
    pole = actor.names["Pole"]
    if any(pole in node.get("children", []) for node in doc["nodes"]):
        raise ValueError("Pole tracks must be in world coordinates")
    px = prop_scale(actor, bank + "00")
    data = bytearray(actor.data)
    mesh = doc["meshes"][doc["nodes"][pole]["mesh"]]
    part = prop_primitive(doc, data, geometry(bank, px))
    part["material"] = mesh["primitives"][0]["material"]
    mesh["primitives"] = [part]
    total = 0
    for clip in doc["animations"]:
        times, original, interpolation = read_tracks(actor, clip)
        refined, tracks = plant(bank, clip["name"], px, original, times, interpolation)
        total += write_tracks(actor, doc, data, clip, times, original, refined, tracks)
    save(output, doc, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(args.path.name, build(args.path, args.output), "additional playback keys")

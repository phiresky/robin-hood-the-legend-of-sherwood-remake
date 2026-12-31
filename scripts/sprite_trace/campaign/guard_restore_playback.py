"""Add sparse in-between samples where glTF interpolation breaks the guard's grip.

Run after guard_restore. By default preserve every existing key. Use --gestures
to also clear free hands and guide partial curls. Both modes preserve the
weapon and all original timestamps.
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from guard_restore_hand import LAYOUTS, palm_frame
from guard_restore_ik import (
    apply,
    arm,
    contact,
    corrections,
    fit,
    norm,
    transpose,
    unit,
)
from guard_restore_release import guide, support_samples
from halberd import prop_scale
from hand_intersections import HandSurfaces
from repair_cast import append_track, save
from stock_playback import world_matrices


def midpoint(values, rotation, interpolation):
    if interpolation == "STEP":
        return values[:-1].copy()
    if interpolation != "LINEAR":
        raise ValueError(f"Unexpected interpolation {interpolation}")
    if not rotation:
        return (values[:-1] + values[1:]) * 0.5
    # At exactly t=1/2 the shortest spherical arc bisects the unit quaternions.
    first, second = values[:-1], values[1:]
    sign = np.where((first * second).sum(1, keepdims=True) < 0, -1, 1)
    return unit(first + sign * second)


def insert(values, middle, selected):
    """Interleave a subset of midpoint values without resampling the input."""
    old = np.arange(len(values))
    old[1:] += np.cumsum(selected)
    result = np.empty(
        (len(values) + selected.sum(), *values.shape[1:]), dtype=values.dtype
    )
    result[old] = values
    result[old[:-1][selected] + 1] = middle[selected]
    return result


def refine(actor, bank, px, tracks, interpolation, times):
    if not any((s + "Curl1", "rotation") in tracks for s in ("Right", "Left")):
        return times, tracks
    bind = actor.transforms()
    for _ in range(5):
        middle = {
            key: midpoint(values, key[1] == "rotation", interpolation[key])
            for key, values in tracks.items()
        }
        world = world_matrices(actor, middle)
        selected = np.zeros(len(world), dtype=bool)
        for side in ("Right", "Left"):
            curl = tracks.get((side + "Curl1", "rotation"))
            if curl is None:
                continue
            angle = LAYOUTS[bank, side].pivots[0][2]
            held = Rotation.from_quat(curl).magnitude() > 0.999 * angle
            keys = np.flatnonzero(held[1:] & held[:-1])
            if not len(keys):
                continue
            active = world[keys]
            directions, marker, targets = contact(actor, side, active, px)
            nodes, anchors, bases, rest = arm(actor, side, active, px)
            axis = unit(np.linalg.solve(bind[nodes[3], :3, :3], palm_frame(side)[:, 2]))
            drift = norm(marker - targets)[:, 0]
            tilt = norm(bases[:, 3] @ axis - directions)[:, 0]
            needs = (drift > 0.038) | (tilt > np.radians(0.5))
            keys = keys[needs]
            if not len(keys):
                continue
            selected[keys] = True
            bases = bases[needs]
            center = apply(transpose(bases[:, 3]), marker[needs] - anchors[needs, 3])
            # Project these midpoints only. Both neighbors are already aligned
            # and we want the smallest local corrections to interpolated poses.
            pose = fit(
                anchors[needs],
                bases,
                center,
                axis,
                targets[needs],
                directions[needs],
                rest,
                keys,
                lock_only=True,
            )
            for node, delta in corrections(nodes, bases, pose):
                values = middle[actor.nodes[node].name, "rotation"]
                values[keys] = (
                    Rotation.from_quat(values[keys]) * Rotation.from_rotvec(delta)
                ).as_quat()

        if not selected.any():
            return times, tracks
        times = insert(times, (times[:-1] + times[1:]) * 0.5, selected)
        if not (np.diff(times) > 0).all():
            raise ValueError("Insufficient time resolution for guard grip refinement")
        tracks = {
            key: insert(values, middle[key], selected) for key, values in tracks.items()
        }
    raise ValueError("Guard grip refinement did not converge")


def gestures(actor, bank, px, tracks, interpolation, times, hands, loop):
    for _ in range(7):
        selected = support_samples(actor, bank, px, tracks)
        if not selected.any():
            return times, guide(actor, bank, px, tracks, hands, loop)
        times = insert(times, (times[:-1] + times[1:]) * 0.5, selected)
        if not (np.diff(times) > 0).all():
            raise ValueError("Insufficient time resolution for guard gestures")
        tracks = {
            key: insert(
                values,
                midpoint(values, key[1] == "rotation", interpolation[key]),
                selected,
            )
            for key, values in tracks.items()
        }
    raise ValueError("Guard hand approach did not converge")


def read_tracks(actor, clip):
    tracks = {}
    interpolation = {}
    times = actor.get(clip["samplers"][0]["input"]).ravel()
    for channel in clip["channels"]:
        sampler = clip["samplers"][channel["sampler"]]
        if not np.array_equal(actor.get(sampler["input"]).ravel(), times):
            raise ValueError("Expected one shared clock across the clip")
        target = channel["target"]
        key = actor.nodes[target["node"]].name, target["path"]
        tracks[key] = actor.get(sampler["output"])
        interpolation[key] = sampler.get("interpolation", "LINEAR")
    return times, tracks, interpolation


def update(actor, doc, data, bank, px, clip, hands=None):
    times, original, interpolation = read_tracks(actor, clip)
    refined, tracks = refine(actor, bank, px, original, interpolation, times)
    if hands is not None:
        refined, tracks = gestures(
            actor,
            bank,
            px,
            tracks,
            interpolation,
            refined,
            hands,
            clip["extras"]["loop"],
        )
    return write_tracks(actor, doc, data, clip, times, original, refined, tracks)


def write_tracks(actor, doc, data, clip, times, original, refined, tracks):
    """Keep the original shared clock unless a new sample was inserted."""
    if len(refined) == len(times):
        for (name, kind), values in tracks.items():
            if values is not original.get((name, kind)):
                append_track(doc, data, clip, (actor.names[name], kind), values)
        return 0
    index = len(doc["accessors"])
    doc["accessors"].append(
        {
            "bufferView": len(doc["bufferViews"]),
            "componentType": 5126,
            "type": "SCALAR",
            "count": len(refined),
            "min": [float(refined[0])],
            "max": [float(refined[-1])],
        }
    )
    doc["bufferViews"].append(
        {"buffer": 0, "byteOffset": len(data), "byteLength": refined.nbytes}
    )
    data.extend(refined.tobytes())
    for sampler in clip["samplers"]:
        sampler["input"] = index
    for (name, kind), values in tracks.items():
        append_track(doc, data, clip, (actor.names[name], kind), values)
    return len(refined) - len(times)


def build(path, output, *, gestures=False):
    if path.resolve() == output.resolve():
        raise ValueError("Use a separate output file")
    actor, doc = subset(path, ())
    bank = path.stem.removesuffix("00")
    if bank not in ("Guard A", "Guard B") or "RightCurlThumb1" not in actor.names:
        raise ValueError("Run guard_restore on the restored guard first")
    px = prop_scale(actor, bank + "00")
    hands = HandSurfaces(actor) if gestures else None
    data = bytearray(actor.data)
    total = 0
    for clip in doc["animations"]:
        try:
            total += update(actor, doc, data, bank, px, clip, hands)
        except ValueError as exc:
            raise ValueError(f"{bank} {clip['name']}: {exc}") from exc
    save(output, doc, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--gestures",
        action="store_true",
        help="Guide free hands and partial curls around the shaft",
    )
    print(f"Added {build(**vars(parser.parse_args()))} playback samples")

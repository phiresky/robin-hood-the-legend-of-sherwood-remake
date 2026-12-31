"""Seat Soldier A's sword and hang it from the belt in hands-free actions.

Each sample stores the mouth and toe of the case in native pixels, then the
roll in degrees around its long axis. Targets are independent measurements
from the game views at the native keys. Times run at 25 ticks per second.
"""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import variant_names

from carryfit import subset
from cast_export import export
from halberd import prop_scale
from hood_fit import add_prop
from reconstruct_sheath_mesh import hanger
from repair_cast import append_track, save, tracks_for, validate
from skin import skin_frames, skin_rows
from sprite_clock import game_keys
from stock_playback import world_matrices

DATA = Path(__file__).with_suffix(".json")
TAB = "Scabbard hanger"
LENGTH = 24.012
SEAT = 3.828
STUD = np.array([0, -1.48, 0.61])


def unit(v):
    lengths = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(lengths < 1e-6) or not np.isfinite(lengths).all():
        raise ValueError("Degenerate equipment frame")
    return v / lengths


def frame(samples):
    """Align the toe first, then roll the crossguard clear of the tunic."""
    p, q = samples[:, :3], samples[:, 3:6]
    if not np.allclose(np.linalg.norm(p - q, axis=1), LENGTH, atol=0.0003):
        raise ValueError("Scabbard length changed")
    y = unit(p - q)
    x = unit(np.cross(y, [0.0, 0.0, 1.0]))
    z = np.cross(x, y)
    angle = np.deg2rad(samples[:, 6:7])
    c, s = np.cos(angle), np.sin(angle)
    return p, np.stack((x * c - z * s, y, z * c + x * s), axis=-1)


def attachment(belt, rest):
    """Let the tab slide along the waist as the upper leg bends.

    The tip of the leather passes just under the belt. The lower edge
    stays on the collar. Work in scabbard space to avoid the guard.
    """
    x, y, z = belt.transpose(2, 0, 1)
    cost = (
        (x - 0.08) ** 2
        + 0.61 * (y - 1.6) ** 2
        + 0.17 * (z - 1.55) ** 2
        + 0.073 * np.sum(rest * rest, axis=1)
        + 8 * np.maximum(1.05 - z, 0) ** 2
    )
    weight = np.exp(-(cost - cost.min(axis=1, keepdims=True)) / 0.68)
    upper = np.einsum("ni,nij->nj", weight / weight.sum(1, keepdims=True), belt)
    upper[:, 2] += 0.18
    axis = upper - STUD
    y = unit(axis)
    x = unit(np.cross(y, [0.0, 0.0, 1.0]))
    scale = np.ones_like(y)
    scale[:, 1] = np.linalg.norm(axis, axis=1) / 3
    return np.stack((x, y, np.cross(x, y)), axis=-1), scale


def check_seat(tracks, px):
    """Never move a weapon that is being held, drawn or hidden."""
    for name in ("Scabbard", "Sword"):
        if not np.allclose(tracks[name, "scale"], 1, atol=0.00001):
            raise ValueError("Expected fully visible sword and case")
    if ("RightCurl1", "rotation") in tracks:
        curl = Rotation.from_quat(tracks["RightCurl1", "rotation"])
        if np.max(curl.magnitude()) > 0.01:
            raise ValueError("A closed sword hand requires an arm fit")
    sword = Rotation.from_quat(tracks["Sword", "rotation"]).as_matrix()
    case = Rotation.from_quat(tracks["Scabbard", "rotation"]).as_matrix()
    offset = (tracks["Sword", "translation"] - tracks["Scabbard", "translation"]) * px
    if not np.allclose(sword, case * [-1, -1, 1], atol=0.0001) or np.any(
        np.linalg.norm(offset + SEAT * sword[:, :, 1], axis=1) > 0.02
    ):
        raise ValueError("The sword is out of the scabbard")


def fit(actor, clip, record, belt, px):
    times = actor.get(clip.samplers[0].input).ravel()
    samples = np.asarray(record["samples"], dtype=float)
    ticks = np.asarray(record["ticks"])
    if (
        clip.extras["actionId"] != record["action"]
        or samples.shape != (len(times) - 1, 7)
        or ticks.shape != times.shape
        or not np.allclose(ticks, times * 25, atol=0.00006, rtol=0)
        or len({s.input for s in clip.samplers}) != 1
    ):
        raise ValueError(f"{clip.name} has an unexpected clock")
    keys = game_keys(clip.extras, times)[:-1]
    measured = np.asarray(record["targets"])
    if measured.shape != (len(keys), 3) or np.any(
        np.linalg.norm(samples[keys, 3:6] - measured, axis=1) > 1.2
    ):
        raise ValueError(f"{clip.name} missed a measured scabbard tip")
    tracks = tracks_for(actor, clip)
    check_seat(tracks, px)
    pose = world_matrices(actor, tracks)[:-1]
    waist = np.array(list(skin_frames(actor, pose, px, skin_rows(actor, belt))))
    p, axes = frame(samples)
    local = (waist - p[:, None]) @ axes
    orient, scale = attachment(local, (actor.v[belt] - actor.v[28264]) * px)
    if np.any((scale[:, 1] < 0.7) | (scale[:, 1] > 1.8)):
        raise ValueError(f"{clip.name} has a detached hanger")
    values = {
        ("Scabbard", "translation"): p / px,
        ("Scabbard", "rotation"): Rotation.from_matrix(axes).as_quat(),
        ("Sword", "translation"): (p + SEAT * axes[:, :, 1]) / px,
        ("Sword", "rotation"): Rotation.from_matrix(axes * [-1, -1, 1]).as_quat(),
        (TAB, "translation"): (p + axes @ STUD) / px,
        (TAB, "rotation"): Rotation.from_matrix(axes @ orient).as_quat(),
        (TAB, "scale"): scale,
    }
    return {
        (key, path): validate(np.vstack([v, v[-1]]), path, len(v), clip.extras["loop"])
        for (key, path), v in values.items()
    }


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Keep the source GLB intact")
    data = json.loads(DATA.read_text())
    bank = data["actions"]
    belt = np.concatenate(data["belt"])
    actor, doc = subset(src, tuple(bank))
    if (
        len(actor.v) != 34027
        or TAB in actor.names
        or variant_names(doc, "Soldier A") != [f"Soldier A{i:02}" for i in range(6)]
        or not np.allclose(actor.v[28264] * 32.22222, [4.79, 34.21, -3.91], atol=0.01)
    ):
        raise ValueError("Expected the restored Soldier A body and its six uniforms")
    px = prop_scale(actor, "Soldier A00")
    binary = bytearray(actor.data)
    doc["materials"].append(
        {
            "name": "Belt leather",
            "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 0.77},
        }
    )
    node = add_prop(doc, binary, TAB, hanger(px))
    nodes = {**actor.names, TAB: node}
    originals = {c.name: c for c in actor.a.animations}
    done = set()
    for raw in doc["animations"]:
        name = raw["name"]
        if name not in bank:
            continue
        if name in done:
            raise ValueError(f"Duplicate action {name}")
        for (bone, path), values in fit(
            actor, originals[name], bank[name], belt, px
        ).items():
            append_track(doc, binary, raw, (nodes[bone], path), values)
        done.add(name)
    if missing := bank.keys() - done:
        raise ValueError(f"Missing actions {sorted(missing)}")
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / src.name
        save(staged, doc, binary)
        export(staged, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

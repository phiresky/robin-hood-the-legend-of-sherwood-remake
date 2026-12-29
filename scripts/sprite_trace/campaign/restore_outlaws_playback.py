"""Interpolate the closed hands, shield, hatchet, and articulated flail together."""

import argparse
import itertools
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_ik import norm, turn, unit
from guard_restore_playback import insert
from halberd import prop_scale
from john_restore_playback import read, sample
from repair_cast import append_track, save
from restore_outlaws import GRIPS, WEAPON, geometry
from stock_playback import world_matrices

LINKS = ("Flail", "Chain", "FlailLink2", "FlailLink3", "FlailLink4", "FlailHead")


def repair_links(tr, px, valid):
    """Anchor each new link at the distal eye, preserving its free swing."""
    error = np.zeros(len(valid))
    for i, (parent, child) in enumerate(itertools.pairwise(LINKS)):
        length = 12.656 if i == 0 else 1.68
        axis = Rotation.from_quat(tr[parent, "rotation"]).as_matrix()[:, :, 1]
        target = tr[parent, "translation"] + axis * (length / px)
        values = tr[child, "translation"]
        error = np.maximum(error, norm(values - target)[:, 0] * px)
        values[valid] = target[valid]
    return error * valid


def grip(a, px, w, bank, side):
    wrist = w[:, a.names[side + "Hand"]]
    basis = unit(wrist[:, :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)
    center, axis = geometry(a, bank, side)
    return wrist[:, :3, 3] * px + basis @ center, basis @ axis


def roles(a, px, w, bank, tr, name):
    """Label actual contacts from the closed fingers and the fitted center."""
    roles = {}
    weapon = WEAPON[bank]
    for side in ("Right", "Left"):
        key = side + "Curl1", "rotation"
        if key not in tr:
            continue
        held = Rotation.from_quat(tr[key]).magnitude() > 0.999 * GRIPS[bank, side][2][0]
        center, _ = grip(a, px, w, bank, side)
        shield = np.zeros(len(w), bool)
        if side == "Right" and "Shield" in name and bank == "WillScarlet":
            shield = held
            roles["Shield", side] = shield
        if (held & ~shield).any():
            roles[weapon, side] = held & ~shield
            gap = norm(center - w[:, a.names[weapon], :3, 3] * px)
            if gap[held & ~shield].max() > 0.02:
                raise ValueError("Invalid closed-hand center")
    return roles


def refine(a, bank, px, clip):
    times, tr, inter = read(a, clip)
    n = len(times)
    if n != len(clip["extras"]["frames"]) + 1:
        raise ValueError("Expected native keys")
    roles_by_key = roles(a, px, world_matrices(a, tr), bank, tr, clip["name"])
    links = bank == "WillScarlet" and ("FlailHead", "rotation") in tr
    if not roles_by_key and not links:
        return times, tr
    for _ in range(8):
        middle = sample(tr, inter)
        w = world_matrices(a, middle)
        select = np.zeros(len(w), bool)
        for (prop, side), held in roles_by_key.items():
            active = held[1:] & held[:-1]
            if not active.any():
                continue
            center, axis = grip(a, px, w, bank, side)
            old = w[:, a.names[prop]]
            spin = turn(unit(old[:, :3, 1]), axis)
            q = middle[prop, "rotation"]
            q[active] = (
                Rotation.from_rotvec(spin[active]) * Rotation.from_quat(q[active])
            ).as_quat()
            if prop == "Shield":
                center += Rotation.from_quat(q).as_matrix()[:, :, 2] * 2.2
            pos = middle[prop, "translation"]
            select |= active & (
                (norm(center - pos * px)[:, 0] > 0.075) | (norm(spin)[:, 0] > 0.015)
            )
            pos[active] = center[active] / px
        if links:
            visible = norm(tr["Flail", "scale"])[:, 0] > 0.01
            select |= repair_links(middle, px, visible[1:] & visible[:-1]) > 0.075
        if not select.any():
            return times, tr
        times = insert(times, (times[1:] + times[:-1]) * 0.5, select)
        tr = {k: insert(v, middle[k], select) for k, v in tr.items()}
        roles_by_key = {
            k: insert(v, v[:-1] & v[1:], select) for k, v in roles_by_key.items()
        }
    raise ValueError("Failed to converge")


def build(path, output):
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in WEAPON:
        raise ValueError("Specify separate output for a known bank")
    a, d = subset(path, ())
    if "RightCurlThumb1" not in a.names:
        raise ValueError("Run restore_outlaws first")
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    total = 0
    for clip in d["animations"]:
        try:
            times, tr = refine(a, bank, px, clip)
        except ValueError as ex:
            raise ValueError(clip["name"]) from ex
        ids = game_keys(clip["extras"], times)
        if len(ids) == len(times):
            continue
        total += len(times) - len(ids)
        index = len(d["accessors"])
        d["accessors"].append(
            {
                "bufferView": len(d["bufferViews"]),
                "componentType": 5126,
                "count": len(times),
                "type": "SCALAR",
                "min": [float(times[0])],
                "max": [float(times[-1])],
            }
        )
        d["bufferViews"].append(
            {"buffer": 0, "byteOffset": len(data), "byteLength": times.nbytes}
        )
        data.extend(times.tobytes())
        for s in clip["samplers"]:
            s["input"] = index
        for (name, kind), v in tr.items():
            append_track(d, data, clip, (a.names[name], kind), v)
    save(output, d, data)
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("output", type=Path)
    print(build(**vars(parser.parse_args())))

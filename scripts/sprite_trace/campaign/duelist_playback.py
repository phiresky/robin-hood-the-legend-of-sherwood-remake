"""Resolve crossed gloves and insert additional Trainer and Scatlock grip keys.

Run after duelist_grips.py with a separate output directory. Original
timestamps remain available to cast_export.export(native=True).
"""

import argparse
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from civilian_clearance import NORMALS
from guard_restore_ik import turn, unit
from hand_intersections import HandSurfaces
from duelist_grips import GRIPS, seat
from guard_restore_playback import insert
from halberd import prop_scale
from john_restore_playback import read, sample
from repair_cast import append_track, save
from restore_outlaws import geometry
from stock_playback import world_matrices


def separate(a, tr, px, skin):
    """Use a separating plane on the skinned gloves to correct crossed fingers."""
    world = world_matrices(a, tr)
    moved = np.zeros(len(world), bool)
    # A shallow finger overlap can clear with a small elbow rotation.
    # Counterrotate at the wrist so the grip axis stays on the shaft.
    for _ in range(4):
        rows = np.array([i for i, n in skin.intersections(world, px)], dtype=int)
        if not len(rows):
            break
        moved[rows] = True
        w = world[rows]
        matrices = (w[:, skin.nodes] @ skin.inv)[:, :, :3]
        points = (
            skin.weights
            @ matrices.transpose(1, 3, 0, 2).reshape(len(skin.nodes) * 4, -1)
        ).reshape(-1, len(rows), 3).transpose(1, 0, 2) * px
        left, right = [points[:, ids] @ NORMALS.T for ids in skin.vertices]
        gap = left.min(1) - right.max(1)
        n = NORMALS[gap.argmax(1)]
        dist = np.maximum(0, 0.35 - gap.max(1))
        for side, sign in (("Left", 1), ("Right", -1)):
            wrist = w[:, a.names[side + "Hand"]][:, :3, 3]
            elbow = w[:, a.names[side + "ForeArm"]][:, :3, 3]
            delta = wrist - elbow
            offset = sign * n * dist[:, None] * 0.65 / px
            rot = Rotation.from_rotvec(
                turn(unit(delta), unit(delta + offset))
            ).as_matrix()
            arm = w[:, a.names[side + "Arm"], :3, :3]
            fore = w[:, a.names[side + "ForeArm"], :3, :3]
            hand = w[:, a.names[side + "Hand"], :3, :3]
            for joint, new in (
                ("ForeArm", np.linalg.solve(arm, rot @ fore)),
                ("Hand", np.linalg.solve(rot @ fore, hand)),
            ):
                key = side + joint, "rotation"
                q = tr[key].copy()
                q[rows] = Rotation.from_matrix(new).as_quat()
                tr[key] = q
        world = world_matrices(a, tr)
    return moved


def refine(a, bank, px, clip, hands, skin):
    t, tr, inter = read(a, clip)
    if len(t) != len(clip["extras"]["frames"]) + 1:
        raise ValueError("Expected native keys")
    masks = {}
    for side in hands:
        key = side + "Curl1", "rotation"
        masks[side] = (
            np.linalg.norm(tr[key][:, :3], axis=1) > 0.05
            if key in tr
            else np.zeros(len(t), bool)
        )
    corrected = separate(a, tr, px, skin).any()
    if corrected:
        seat(a, bank, tr, px, hands, masks)
    for iteration in range(7):
        active = {s: v[:-1] & v[1:] for s, v in masks.items()}
        middle = sample(tr, inter)
        moved = separate(a, middle, px, skin)
        shifts, turns = seat(a, bank, middle, px, hands, active)
        selected = moved | (shifts > 0.075) | (turns > 0.015)
        if not selected.any():
            break
        t = insert(t, (t[:-1] + t[1:]) * 0.5, selected)
        tr = {k: insert(v, middle[k], selected) for k, v in tr.items()}
        masks = {k: insert(v, active[k], selected) for k, v in masks.items()}
    return t, tr, corrected


def build(path, output):
    path, output = Path(path), Path(output)
    bank = path.stem
    if path.resolve() == output.resolve() or bank not in ("Trainer", "Scatlock"):
        raise ValueError(path)
    a, d = subset(path, ())
    if "RightCurl1" not in a.names:
        raise ValueError("Apply duelist_grips first")
    px = prop_scale(a, bank)
    data = bytearray(a.data)
    hands = {s: (None, *geometry(a, bank, s, GRIPS)) for s in ("Right", "Left")}
    skin = HandSurfaces(a)
    added = 0
    for clip in d["animations"]:
        t, tr, corrected = refine(a, bank, px, clip, hands, skin)
        native = game_keys(clip["extras"], t)
        if len(t) == len(native):
            if not corrected:
                continue
            for (name, kind), v in tr.items():
                if name.endswith(("ForeArm", "Hand")) or name in (
                    "Shield",
                    "Sword",
                    "Axe",
                ):
                    append_track(d, data, clip, (a.names[name], kind), v)
            continue
        added += len(t) - len(native)
        index = len(d["accessors"])
        d["accessors"].append(
            dict(
                bufferView=len(d["bufferViews"]),
                componentType=5126,
                count=len(t),
                type="SCALAR",
                min=[float(t[0])],
                max=[float(t[-1])],
            )
        )
        d["bufferViews"].append(
            dict(buffer=0, byteOffset=len(data), byteLength=t.nbytes)
        )
        data.extend(t.tobytes())
        for s in clip["samplers"]:
            s["input"] = index
        for (name, kind), v in tr.items():
            append_track(d, data, clip, (a.names[name], kind), v)
    save(output, d, data)
    return added


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("path", type=Path)
    p.add_argument("output", type=Path)
    print(build(**vars(p.parse_args())))

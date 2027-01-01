"""Fit Soldier A's backward falls, unconscious holds and fatal landings.

The sword travels with its case or with the right hand. The shield always
has its own path. Each action keeps the original game clock and cues.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import variant_names

import forest_stage
from forest_draw import pack
from forest_fall import BONES, check_clock, floor, grounded
from forest_stance import register
from greatsword_falls import fit_grip, replace
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import rotations
from shield_fit import GRIP
from shield_scabbard import SEAT, STUD, TAB, attachment
from skin import skin_frames, skin_rows
from sprite_origin import NAME as ORIGIN
from sprite_origin import add_origin
from stock_playback import world_matrices

BACK = "FallingBackUpright"
DRAWN = "FallingBackSword"
FAINT = "BeingUnconscious"
ARMED = "BeingUnconsciousSword"
FLAT = "BeingDeadFallenBack"
BLADE = "BeingDeadFallenBackSword"
FALL = [[3, 0, 0], [1, 7, 0], [1, 7, 0], [1, 7, 0], [1, 7, 0], [2, 2, 0], [1, 0, 0]]
STILL = [[1, 0, 0]]
ACTIONS = {
    BACK: (44, FALL),
    FAINT: (48, STILL),
    FLAT: (45, STILL),
    DRAWN: (107, FALL),
    ARMED: (108, STILL),
    BLADE: (109, STILL),
}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(record, count, drawn):
    """Read positions in native pixels, local joint angles in degrees and rigid prop quaternions."""
    props = ("shield", "case", "sword") if drawn else ("shield", "case")
    if set(record) != {"travel", "hips", "joints", *props} or set(
        record["joints"]
    ) != set(BONES):
        raise ValueError("Unexpected shield motion channels")

    def channel(key, n):
        values = np.asarray(key, dtype=float)
        if values.shape != (count, n) or not np.isfinite(values).all():
            raise ValueError(f"Expected {count} finite rows of {n} values")
        return values

    columns = [channel(record["travel"], 2), channel(record["hips"], 3)]
    columns.extend(channel(record["joints"][joint], 3) for joint in BONES)
    for name in props:
        part = channel(record[name], 7)
        q = part[:, 3:]
        if not np.allclose(np.linalg.norm(q, axis=1), 1.0, rtol=0, atol=2e-6) or np.any(
            (q[:-1] * q[1:]).sum(1) <= 0
        ):
            raise ValueError(
                f"{name} rotations must be unit quaternions on a continuous arc"
            )
        columns.append(part)
    return np.column_stack(columns)


def side_belt(actor, px):
    """Let the leather tab follow the belt around the left hip during a fall."""
    dominant = np.asarray(actor.ids)[
        actor.j[np.arange(len(actor.v)), actor.w.argmax(axis=1)]
    ]
    x, y, _ = (actor.v * px).T
    ids = np.flatnonzero(
        (dominant == actor.names["Hips"]) & (x > 3.0) & (abs(y - 34.12) < 0.77)
    )
    if len(ids) != 377:
        raise ValueError("Unexpected Soldier A waist")
    rest = actor.v[ids] * px - [5.6, 34.2, 0.0]
    return skin_rows(actor, ids), rest


def belt_tracks(actor, world, px, belt, tr):
    weights, rest = belt
    p = tr["Scabbard", "translation"] * px
    case = Rotation.from_quat(tr["Scabbard", "rotation"]).as_matrix()
    waist = np.array(list(skin_frames(actor, world, px, weights)))
    frame, scale = attachment((waist - p[:, None]) @ case, rest)
    if np.any((scale[:, 1] < 0.62) | (scale[:, 1] > 2.0)):
        raise ValueError("The sword hanger left the belt")
    tr[TAB, "translation"] = (p + case @ STUD) / px
    tr[TAB, "rotation"] = Rotation.from_matrix(case @ frame).as_quat()
    tr[TAB, "scale"] = scale


def pose(actor, first, px, skin, belt, values, drawn):
    """Apply the two separate hand constraints before leveling the whole rig."""
    count = len(values)
    tr = {
        key: np.repeat(a[:1], count, axis=0)
        for key, a in first.items()
        if key[0] not in {ORIGIN, TAB} and (drawn or not key[0].startswith("RightCurl"))
    }
    tr["Hips", "translation"] = values[:, 2:5] * (100.0 / px)
    j = 5
    for name in BONES:
        tr[name, "rotation"] = rotations(actor, name, values[:, j : j + 3])
        j += 3
    grip = values[:, j : j + 3]
    board = Rotation.from_quat(values[:, j + 3 : j + 7]).as_matrix()
    mouth = values[:, j + 7 : j + 10]
    case = Rotation.from_quat(values[:, j + 10 : j + 14]).as_matrix()
    if drawn:
        hilt = values[:, j + 14 : j + 17]
        blade = Rotation.from_quat(values[:, j + 17 : j + 21]).as_matrix()
    else:
        hilt = mouth + SEAT * case[:, :, 1]
        blade = case * [-1.0, -1.0, 1.0]
    for name, position, rotation in (
        ("Shield", grip - board @ GRIP, board),
        ("Scabbard", mouth, case),
        ("Sword", hilt, blade),
    ):
        tr[name, "translation"] = position / px
        tr[name, "rotation"] = Rotation.from_matrix(rotation).as_quat()
        tr[name, "scale"] = np.ones((count, 3))
    world = world_matrices(actor, tr)
    fit_grip(actor, tr, world, px, "Left", grip, board[:, :, 1], np.ones(count))
    if drawn:
        fit_grip(actor, tr, world, px, "Right", hilt, blade[:, :, 1], np.ones(count))
    world = world_matrices(actor, tr)
    belt_tracks(actor, world, px, belt, tr)
    register(tr, floor(actor, world, px, skin), px, travel=values[:, :2])
    for name in ("Shield", "Scabbard", "Sword", TAB):
        tr[name, "translation"] += tr[ORIGIN, "translation"]
    return tr


def template(actor, clips):
    _, first, _ = read_tracks(actor, clips["WaitingSword"])
    if not all((side + "Curl1", "rotation") in first for side in ("Left", "Right")):
        raise ValueError("Expected the closed sword and shield hands")
    return first


def motions(actor, first, px, data):
    if set(data) != {BACK, DRAWN, FLAT, BLADE}:
        raise ValueError("Expected the two backward falls and separate fatal poses")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    belt = side_belt(actor, px)
    paths = {}
    for name, hold, flat, drawn in (
        (BACK, FAINT, FLAT, False),
        (DRAWN, ARMED, BLADE, True),
    ):
        curve = CubicSpline(
            np.arange(31) / 2,
            rows(data[name], 31, drawn),
            bc_type=("natural", "clamped"),
            extrapolate=False,
        )

        def evaluate(ticks, curve=curve, drawn=drawn):
            return pose(actor, first, px, skin, belt, curve(ticks), drawn)

        ticks, tr = grounded(actor, px, skin, 15, evaluate, ())
        # Choose continuous quaternion signs before copying the final pose.
        # A long shield sweep can change the sign of the last key.
        for key in tr:
            if key[1] == "rotation":
                tr[key] = forest_stage.samples(tr[key], key[1], len(ticks))
        paths[name] = ticks, tr
        paths[hold] = np.zeros(1), {key: v[-1:] for key, v in tr.items()}
        paths[flat] = (
            np.zeros(1),
            pose(actor, first, px, skin, belt, rows(data[flat], 1, drawn), drawn),
        )
    return paths


def build(src, dst):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(ACTIONS))
    if (
        len(actor.v) != 34027
        or TAB not in actor.names
        or variant_names(doc, "Soldier A") != [f"Soldier A{i:02}" for i in range(6)]
    ):
        raise ValueError("Expected the belted, six-uniform Soldier A")
    for name in ACTIONS:
        check_clock(name, sources[name][0], ACTIONS)
    add_origin(doc)
    paths = motions(
        actor, template(actor, clips), prop_scale(actor, "Soldier A00"), controls()
    )
    binary = bytearray(actor.data)
    replace(doc, binary, sources, paths, {})
    pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

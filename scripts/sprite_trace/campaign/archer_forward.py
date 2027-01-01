"""Restore the Archer's forward falls and the matching resting poses.

Trace bow tips and the fletching on all sixteen headings. The melee and
ranged actions have identical artwork and clocks, including their holds.
The Archer keeps the bow in his left hand and folds the right arm over
the wound. The upright action carries the bow behind the quiver.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation
from scripts.third_person.actors import variant_names

import forest_stage
from archer_restore_wood import DEPTH, TIP
from forest_draw import pack
from forest_fall import ACTIONS as FORWARD_ACTIONS
from forest_fall import BONES, check_clock, floor, grounded
from forest_stance import register
from greatsword_falls import fit_grip, replace
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import rotations
from skin import skin_rows
from sprite_origin import NAME as ORIGIN
from sprite_origin import add_origin
from stock_playback import world_matrices

UPRIGHT = "DyingUpright"
REST = "BeingDead"
ARMED = "DyingSword"
HELD = "BeingDeadSword"
FALL = FORWARD_ACTIONS[UPRIGHT][1]
STILL = FORWARD_ACTIONS[REST][1]
TWINS = {"DyingBow": (112, ARMED), "BeingDeadBow": (113, HELD)}
ACTIONS = {
    UPRIGHT: (41, FALL),
    REST: (47, STILL),
    ARMED: (105, FALL),
    HELD: (106, STILL),
    "DyingBow": (112, FALL),
    "BeingDeadBow": (113, STILL),
}
END = 19
BOW = (1.0, 1.071, 0.838)
CASE = (0.62, 0.9, 0.62)
GRIP = 0.33
EQUIPMENT = ("Bow", "Quiver", "Upper string", "Lower string")


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def rows(record, count):
    """Unpack native pixel positions, joint angles, prop rotations and finger closure."""
    if set(record) != {"travel", "hips", "joints", "bow", "case", "fingers"} or set(
        record["joints"]
    ) != set(BONES):
        raise ValueError("Unexpected Archer motion channels")

    def read(data, width):
        values = np.asarray(data, dtype=float)
        if values.shape != (count, width) or not np.isfinite(values).all():
            raise ValueError(f"Expected {count} finite rows of {width} values")
        return values

    body = [read(record["travel"], 2), read(record["hips"], 3)]
    body.extend(read(record["joints"][joint], 3) for joint in BONES)
    for name in ("bow", "case"):
        rigid = read(record[name], 7)
        q = rigid[:, 3:]
        if not np.allclose(np.linalg.norm(q, axis=1), 1.0, rtol=0, atol=2e-6) or np.any(
            (q[1:] * q[:-1]).sum(1) <= 0
        ):
            raise ValueError(f"Expected a continuous arc of unit {name} rotations")
        body.append(rigid)
    fingers = read(record["fingers"], 2)
    if np.any((fingers < 0) | (fingers > 1)):
        raise ValueError("Finger closure must be between zero and one")
    return np.column_stack(body), fingers


def template(actor, clips):
    """Reuse the two closed hands, including the independent thumb joints."""
    _, first, _ = read_tracks(actor, clips["WaitingSword"])
    for side in ("Left", "Right"):
        for joint in ("1", "2", "3", "Thumb1", "Thumb2"):
            key = side + "Curl" + joint, "rotation"
            if key not in first:
                raise ValueError("Expected the restored Archer's articulated hands")
    return first


def equipment(tr, bow, case, px, scale=BOW):
    """Anchor two straight half strings to the nocks of the same rigid bow."""
    n = len(bow)
    wood = Rotation.from_quat(bow[:, 3:])
    p = bow[:, :3] / px
    tr["Bow", "translation"] = p
    tr["Bow", "rotation"] = wood.as_quat()
    tr["Bow", "scale"] = np.broadcast_to(scale, (n, 3))
    tr["Quiver", "translation"] = case[:, :3] / px
    tr["Quiver", "rotation"] = Rotation.from_quat(case[:, 3:]).as_quat()
    tr["Quiver", "scale"] = np.broadcast_to(CASE, (n, 3))
    tip = TIP * scale[1]
    depth = DEPTH * scale[2]
    for name, sign in (("Upper string", 1), ("Lower string", -1)):
        tr[name, "translation"] = p + wood.apply([0.0, sign * tip, -depth])
        tr[name, "rotation"] = Rotation.from_matrix(
            wood.as_matrix() * [-sign, -sign, 1]
        ).as_quat()
        tr[name, "scale"] = np.broadcast_to([1.0, tip / 1.78, 1.0], (n, 3))


def body_tracks(actor, first, px, body, fingers):
    n = len(body)
    tr = {}
    for key, v in first.items():
        name = key[0]
        if name == ORIGIN:
            continue
        if "Curl" in name:
            axis = Rotation.from_quat(v[:1]).as_rotvec()
            amount = fingers[:, 0 if name.startswith("Left") else 1]
            tr[key] = Rotation.from_rotvec(amount[:, None] * axis).as_quat()
        else:
            tr[key] = np.repeat(v[:1], n, axis=0)
    tr["Hips", "translation"] = body[:, 2:5] * (100.0 / px)
    for i, name in enumerate(BONES):
        start = 5 + 3 * i
        tr[name, "rotation"] = rotations(actor, name, body[:, start : start + 3])
    bow = body[:, -14:-7]
    equipment(tr, bow, body[:, -7:], px)
    return tr


def place(tr, px, travel, bottom):
    register(tr, bottom, px, travel=travel)
    # register already moves Bow. The Archer names his two string nodes
    # differently from the forest rig.
    for name in ("Quiver", "Upper string", "Lower string"):
        tr[name, "translation"] += tr[ORIGIN, "translation"]
    return tr


def pose(actor, first, px, skin, body, fingers, held, *, grip=GRIP, support=floor):
    tr = body_tracks(actor, first, px, body, fingers)
    bow = body[:, -14:-7]
    n = len(body)
    world = world_matrices(actor, tr)
    if held:
        # Project after interpolation so the shaft cannot slip through the
        # fist between two independently fitted poses.
        pole = Rotation.from_quat(bow[:, 3:]).as_matrix()[:, :, 1]
        fit_grip(
            actor, tr, world, px, "Left", bow[:, :3] + grip * pole, -pole, np.ones(n)
        )
        world = world_matrices(actor, tr)
    return place(tr, px, body[:, :2], support(actor, world, px, skin))


def string_samples(curves, px):
    """Bound the gap between a rotating limb tip and a linearly moving string pin."""
    ticks = np.arange(round(curves.x[-1] * 12) + 1) / 12
    rotations = Rotation.from_quat(curves(ticks)[:, -11:-7])
    angle = (rotations[:-1].inv() * rotations[1:]).magnitude()
    radius = np.hypot(TIP * BOW[1], DEPTH * BOW[2]) * px
    # Subdivide only fast sweeps. Leave margin for angular acceleration
    # when the floor solver inserts additional, unevenly spaced keys.
    limit = 2 * np.arccos(1.0 - 0.0012 / radius)
    extra = []
    for i in np.flatnonzero(angle > limit):
        steps = int(np.ceil(angle[i] / limit))
        extra.extend((i + np.arange(1, steps) / steps) / 12)
    return extra


def fall(actor, first, px, skin, record, held, end, *, grip=GRIP, support=floor):
    """Fit one fall at half-tick spacing and return the exact landing."""
    times = np.arange(end * 2 + 1) / 2.0
    body, fingers = rows(record, len(times))
    if held and not np.all(fingers[:, 0] == 1.0):
        raise ValueError("The grip must stay closed around the bow")
    curves = CubicSpline(times, body, bc_type=("natural", "clamped"), extrapolate=False)
    curl = PchipInterpolator(times, fingers, extrapolate=False)

    def evaluate(t):
        return pose(
            actor, first, px, skin, curves(t), curl(t), held, grip=grip, support=support
        )

    ticks, tr = grounded(
        actor, px, skin, end, evaluate, string_samples(curves, px), support=support
    )
    for key in tr:
        if key[1] == "rotation":
            tr[key] = forest_stage.samples(tr[key], key[1], len(ticks))
    return (ticks, tr), (np.zeros(1), {key: v[-1:] for key, v in tr.items()})


def motions(actor, first, px, data):
    if set(data) != {UPRIGHT, ARMED}:
        raise ValueError("Expected the stowed and held Archer falls")
    skin = skin_rows(actor, np.arange(len(actor.v)))
    paths = {}
    for name, hold in ((UPRIGHT, REST), (ARMED, HELD)):
        paths[name], paths[hold] = fall(
            actor, first, px, skin, data[name], name == ARMED, END
        )
    return paths


def apply(src, dst, actions, twins, fit, data, *, loops=()):
    """Preserve the other actions and the six uniform palettes in a restored Archer."""
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(actions))
    if len(actor.v) != 33762 or variant_names(doc, "Archer") != [
        f"Archer{i:02}" for i in range(6)
    ]:
        raise ValueError("Expected the restored six-uniform Archer")
    for name in actions:
        check_clock(name, sources[name][0], actions, loop=name in loops)
    if ORIGIN not in actor.names:
        add_origin(doc)
    elif (
        doc["nodes"][actor.names[ORIGIN]].get("extras", {}).get("spriteOrigin")
        is not True
    ):
        raise ValueError("Invalid Archer registration marker")
    paths = fit(actor, template(actor, clips), prop_scale(actor, "Archer00"), data)
    binary = bytearray(actor.data)
    replace(doc, binary, sources, paths, twins)
    pack(doc, binary, dst)


def build(src, dst):
    apply(src, dst, ACTIONS, TWINS, motions, controls())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

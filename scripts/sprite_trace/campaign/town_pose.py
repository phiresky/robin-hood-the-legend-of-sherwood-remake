"""Shared body, scabbard and weapon controls for Robin's town disguise."""

import numpy as np
from scipy.spatial.transform import Rotation

import forest_stage
from archer_restore_wood import DEPTH, TIP
from forest_draw import pack
from forest_fall import BONES, check_clock, floor
from forest_stance import register
from greatsword_falls import replace
from guard_restore_playback import read_tracks
from halberd import prop_scale
from john_gait import rotations
from sprite_origin import NAME as ORIGIN
from stock_playback import world_matrices
from town_case import SEAT

QUIVER = (0.795, 1.0, 0.795)
STOWED = (1.0, 1.0, 0.777)
RIGID = (1.0, 1.0, 1.0)
STOWED_ITEMS = ("bow", "quiver", "scabbard")
GEAR = ("Bow", "Upper string", "Lower string", "Quiver", "Scabbard", "Sword")
FIRST_ITEM = 5 + len(BONES) * 3


def controls(record, n, *, drawn=False):
    """Read marker travel, local bones, prop poses and finger closure."""
    items = (*STOWED_ITEMS, "sword") if drawn else STOWED_ITEMS
    if set(record) != {"hips", "joints", "travel", "fingers", *items} or set(
        record["joints"]
    ) != set(BONES):
        raise ValueError("Unexpected RobinTown channels")

    def read(data, width):
        value = np.asarray(data, dtype=float)
        if value.shape != (n, width) or not np.isfinite(value).all():
            raise ValueError(f"Expected {n} finite rows of {width} values")
        return value

    body = [read(record["travel"], 2), read(record["hips"], 3)]
    body.extend(read(record["joints"][joint], 3) for joint in BONES)
    for name in items:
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
    return np.column_stack([*body, fingers])


def template(actor, clips):
    """The two hands close differently over the stave and sword grip."""
    _, first, _ = read_tracks(actor, clips["WaitingUpright"])
    first.pop((ORIGIN, "translation"), None)
    for side, action in (("Left", "TransitionLoadingBow"), ("Right", "WaitingSword")):
        _, pose, _ = read_tracks(actor, clips[action])
        for digit in ("1", "2", "3", "Thumb1", "Thumb2"):
            key = side + "Curl" + digit, "rotation"
            if key not in pose:
                raise ValueError("Expected articulated town gloves")
            first[key] = pose[key][:1]
    return first


def equipment(tr, row, px, *, drawn=False, bow=STOWED):
    """Keep the sword seated and both string pins on the moving nocks."""

    def put(name, pos, rotation, scale=RIGID):
        tr[name, "translation"] = pos
        tr[name, "rotation"] = rotation.as_quat()
        tr[name, "scale"] = np.broadcast_to(scale, (len(row), 3))

    def item(j):
        start = FIRST_ITEM + j * 7
        return row[:, start : start + 3] / px, Rotation.from_quat(
            row[:, start + 3 : start + 7]
        )

    p, stave = item(0)
    put("Bow", p, stave, bow)
    put("Quiver", *item(1), QUIVER)
    for name, sign in (("Upper string", 1), ("Lower string", -1)):
        tip = sign * TIP * bow[1]
        point = p + stave.apply([0.0, tip, -DEPTH * bow[2]])
        direction = Rotation.from_matrix(stave.as_matrix() * [-sign, -sign, 1.0])
        put(name, point, direction, (1.0, abs(tip) / 1.79, 1.0))
    base, case = item(2)
    put("Scabbard", base, case)
    if drawn:
        put("Sword", *item(3))
    else:
        grip = base + case.apply([0.0, SEAT, 0.0])
        blade = Rotation.from_matrix(case.as_matrix() * [-1.0, -1.0, 1.0])
        put("Sword", grip, blade)


def tracks(actor, first, px, row, *, drawn=False, bow=STOWED):
    tr = {}
    for key, value in first.items():
        name = key[0]
        if "Curl" in name:
            axis = Rotation.from_quat(value[:1]).as_rotvec()
            amount = row[:, -2 if name.startswith("Left") else -1]
            tr[key] = Rotation.from_rotvec(amount[:, None] * axis).as_quat()
        else:
            tr[key] = np.repeat(value[:1], len(row), axis=0)
    tr["Hips", "translation"] = row[:, 2:5] * (100.0 / px)
    for j, name in enumerate(BONES):
        tr[name, "rotation"] = rotations(actor, name, row[:, 5 + j * 3 : 8 + j * 3])
    equipment(tr, row, px, drawn=drawn, bow=bow)
    return tr


def place(actor, tr, px, skin, travel):
    world = world_matrices(actor, tr)
    register(tr, floor(actor, world, px, skin), px, travel=travel)
    for name in GEAR[1:]:
        tr[name, "translation"] = tr[name, "translation"] + tr[ORIGIN, "translation"]
    return tr


def apply(src, dst, actions, motions, *, loops=()):
    actor, doc, clips, sources = forest_stage.prepare(src, src, dst, tuple(actions))
    if (
        "Town hood" not in actor.names
        or ORIGIN not in actor.names
        or doc["nodes"][actor.names[ORIGIN]].get("extras", {}).get("spriteOrigin")
        is not True
    ):
        raise ValueError("Expected the town disguise after the scabbard pass")
    for name in actions:
        check_clock(name, sources[name][0], actions, loop=name in loops)
    px = prop_scale(actor, "RobinTown")
    paths = motions(actor, template(actor, clips), px)
    binary = bytearray(actor.data)
    replace(doc, binary, sources, paths, {})
    pack(doc, binary, dst)

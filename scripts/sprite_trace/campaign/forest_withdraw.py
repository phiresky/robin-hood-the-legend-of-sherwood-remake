"""Fit Robin's recoil, arrow removal and recovery while he holds the bow."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation, RotationSpline

import forest_arrow as arrow
import forest_draw as draw
import forest_stance as stance
import forest_transfer as transfer
from carryfit import subset
from forest_bow_reaction import CONTACT, PULL, pin
from forest_equip import STEPS
from forest_grasp import Arm
from forest_load import LOAD
from forest_transfer import smooth
from guard_restore_playback import read_tracks
from halberd import prop_scale
from skin import skin_batch
from sprite_clock import game_keys
from stock_playback import world_matrices


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def stance_path(actor, tr, world, data, px, t):
    """The rear foot rocks on the ball, the other turns around its heel."""
    bind = actor.transforms()
    base = PchipInterpolator(np.arange(10), data["floor"])(t)
    for side in stance.SOLES:
        boot = stance.Boot(actor, bind, world, px, side, np.full(len(t), 9.0), base)
        angle = PchipInterpolator(np.arange(10), data[side.lower() + "Knee"])(t)
        pole = np.deg2rad(angle)
        boot.pole = np.column_stack((np.sin(pole), 0 * t, np.cos(pole)))
        if side == "Left":
            yaw = stance.swivel(np.deg2rad(-38.0 - 15.0 * smooth(t, 4.0, 5.0)), 1)
            boot.ankle += (boot.yaw - yaw) @ [0.0, 0.0, -2.45]
            boot.yaw = yaw
            boot.plant(tr, bind)
            continue

        recoil = np.minimum(t, 5.0)
        yaw = PchipInterpolator(
            np.arange(6), [-119.0, -94.0, -87.0, -94.0, -119.0, -119.0]
        )(recoil)
        dip = PchipInterpolator(np.arange(6), [0.0, 13.0, 16.0, 13.0, 0.0, 0.0])(recoil)
        turn, tilt = stance.swivel(np.deg2rad(yaw), 1), np.deg2rad(dip)
        ball = np.array([0.0, -stance.SOLES[side][1], 5.56])
        move = (boot.yaw - turn @ stance.swivel(tilt, 0)) @ ball
        boot.ankle += move
        boot.yaw = turn
        # The lowest point moves from the heel to the toes as the foot rolls.
        rows, _, _ = boot.plate(bind)
        boot.solve(tr, tilt, 0 * t)
        changed = world_matrices(actor, tr)
        mesh = skin_batch(rows, changed[:, actor.ids] @ actor.inv)
        boot.solve(tr, tilt, base - mesh[:, :, 1].min(1) * px)
    return base


def carry(actor, tr, world, data, hand, px, t):
    """Apply the measured handle corrections over the existing bow sweep."""
    keys = np.arange(len(data["bow"]))
    rows = np.asarray(data["bow"])
    origin = tr["Bow", "translation"] * px
    size = tr["Bow", "scale"]
    path = Rotation.from_quat(tr["Bow", "rotation"])
    rotation = Rotation.from_quat(rows[:, 3:7]) * path[::STEPS].inv()
    center = origin + PchipInterpolator(keys, rows[:, :3] - origin[::STEPS])(t)
    scale = size + PchipInterpolator(keys, rows[:, 7:] - size[::STEPS])(t)
    r = RotationSpline(keys, rotation)(t) * path
    bow = transfer.rig_bow(tr, px, center, r, scale, np.zeros_like(center))
    for node in ("Top string", "Bottom string"):
        tr[node, "scale"][:, [0, 2]] *= 0.45
    controls = np.asarray(data["left"])
    seed = draw.arm_pose(controls[:, 0], controls[:, 1:], t * STEPS)
    draw.hold_bow(Arm(actor, world, "Left", px), tr, seed, hand, center, bow)


def tip_path(t, shoulder, direction, px, grip):
    """Stay embedded through pose 5, pull clear of the sleeve and let go."""
    reach = np.interp(t, [5, 7, 8], [0.24, 0.24, 0.04]) * px
    tip = shoulder + 1.3 * direction
    start, end = 5 * STEPS, 8 * STEPS
    hold = np.array(grip, dtype=float)
    hold[0] = tip[start] - direction[start] * reach[start]
    held = slice(start, end + 1)
    contact = PchipInterpolator(np.arange(5, 9), hold)(t[held])
    # Lift the point over the sleeve before swinging it across the body.
    u = np.minimum(1.0, (t[held] - 5.0) / 0.64)
    contact += np.sin(u * np.pi)[:, None] ** 2 * [-2.1, 3.8, 2.1]
    tip[held] = contact + reach[held, None] * direction[held]
    elapsed = t[end:] - 8.0
    tip[end:] = tip[end] + np.column_stack(
        (1.66 * elapsed, -11.53 * elapsed - 2 * elapsed**2, -5.07 * elapsed)
    )
    return tip, tip - direction * reach[:, None]


def extract(actor, tr, data, hand, px, t):
    world = world_matrices(actor, tr)
    rows = np.asarray(data["shaft"])
    shaft = RotationSpline(rows[:, 0], Rotation.from_quat(rows[:, 1:]))(t * STEPS)
    direction = shaft.as_matrix()[:, :, 1]
    shoulder = pin(actor, world, px, CONTACT)
    tip, target = tip_path(t, shoulder, direction, px, data["grip"])
    tr[arrow.ARROW, "translation"] = tip / px
    tr[arrow.ARROW, "rotation"] = shaft.as_quat()
    tr[arrow.ARROW, "scale"] = (t < 9.0)[:, None] * [0.84, 1.0, 0.84]

    chain = Arm(actor, world, "Right", px)
    rows = np.asarray(data["right"])
    seed = draw.arm_pose(rows[:, 0], rows[:, 1:], t * STEPS)
    fingers = np.asarray(data["fingers"])
    near = smooth(t * STEPS, 225.0, 235.0) * (1.0 - smooth(t, 8.12, 8.28))
    closed = smooth(t * STEPS, 236.0, 240.0) * (1.0 - smooth(t, 7.21, 7.91))
    held = ((t >= 5.0) & (t <= 8.0)).astype(float)
    offset = near[:, None] * np.r_[fingers[12:], 0.0]
    pose, marker = chain.fit(
        seed, target, direction, offset, np.zeros_like(offset), held
    )
    relaxed = np.asarray(hand["angles"][0])
    bends = relaxed + closed[:, None] * (fingers[:12] - relaxed)
    chain.write(tr, pose, marker, closed[:, None] * hand["curl"], bends)


def parent_arrow(tr, ready):
    """Express the loose shaft in the next clip's stationary nock frame.

    The wrist grips the middle of this arrow. Leaving the parent stationary
    keeps the point on its measured path even between the rotation keys.
    """
    base = ready[arrow.NOCK, "translation"][0]
    q = Rotation.from_quat(ready[arrow.NOCK, "rotation"][0])
    x = tr[arrow.ARROW, "translation"]
    tr[arrow.ARROW, "translation"] = q.inv().apply(x - base)
    r = Rotation.from_quat(tr[arrow.ARROW, "rotation"])
    tr[arrow.ARROW, "rotation"] = (q.inv() * r).as_quat()
    tr[arrow.NOCK, "rotation"] = np.tile(q.as_quat(), (len(x), 1))
    tr[arrow.NOCK, "translation"] = np.tile(base, (len(x), 1))


def withdraw(actor, raw, ready, px, data):
    t = np.arange(9 * STEPS + 1) / STEPS
    tr = {k: v[:-1].astype(float) for k, v in raw.items()}
    w = world_matrices(actor, tr)
    ground = stance_path(actor, tr, w, data, px, t)
    stance.staff(tr, px, t * STEPS, data["staff"])
    hands = transfer.controls()
    carry(actor, tr, w, data, hands["Left"], px, t)
    extract(actor, tr, data, hands["Right"], px, t)
    stance.register(tr, ground, px)
    parent_arrow(tr, ready)
    return tr


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output for extraction")
    actor, doc = subset(src, (PULL, LOAD))
    clips = {c["name"]: c for c in doc["animations"]}
    _, ready, _ = read_tracks(actor, clips[LOAD])
    c = clips[PULL]
    times, raw, kind = read_tracks(actor, c)
    if (arrow.NOCK, "translation") not in ready or (
        stance.ORIGIN,
        "translation",
    ) in raw:
        raise ValueError("Expected the restored draw and an unregistered extraction")
    if (
        len(times) != 9 * STEPS + 2
        or c["extras"]["actionDone"] != 9
        or c["extras"]["loop"]
        or kind[arrow.ARROW, "scale"] != "STEP"
        or not np.array_equal(
            game_keys(c["extras"], times), np.r_[np.arange(10) * STEPS, len(times) - 1]
        )
    ):
        raise ValueError("Arrow extraction timing or visibility changed")
    tr = withdraw(actor, raw, ready, prop_scale(actor, "RobinHood"), controls())
    binary = bytearray(actor.data)
    draw.write(actor, doc, binary, c, tr, {}, visibility="STEP")
    draw.pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

"""Fit Robin's level and elevated shots to their shared aim and ready poses."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
from scipy.spatial.transform import Rotation, RotationSpline, Slerp

import forest_arrow as arrow
import forest_draw as draw
import forest_stance as stance
import forest_transfer as transfer
from carryfit import subset
from forest_archery import FLIGHT, REST, SHOT
from forest_bow_path import DEPTH
from forest_equip import STEPS
from forest_grasp import Arm
from forest_load import LOAD
from forest_transfer import smooth
from guard_restore_ik import unit
from guard_restore_playback import read_tracks
from halberd import prop_scale
from sprite_clock import game_keys
from stock_playback import world_matrices

START = {SHOT: 6, SHOT + "Up": 8}


def controls():
    return json.loads(Path(__file__).with_suffix(".json").read_bytes())


def travel(t, reach):
    """Accelerate under string tension, then coast to the release event.

    The first few milliseconds let the fingertips open. A quarter-cycle of
    the bow's restoring force gives a continuous speed at separation.
    """
    if not 0 < reach < FLIGHT:
        raise ValueError("Invalid distance to the brace plane")
    delay = 0.058

    def clock(t):
        return (t + delay * np.expm1(-t / delay)) / (1 + delay * np.expm1(-1 / delay))

    elapsed = clock(np.asarray(t))
    speed = FLIGHT + reach * (np.pi / 2 - 1)
    period = reach * np.pi / 2 / speed
    u = np.minimum(elapsed / period, 1.0)
    distance = (
        reach * (1 - np.cos(u * np.pi / 2)) + np.maximum(elapsed - period, 0) * speed
    )
    detach = brentq(lambda when: clock(when) - period, 0.0, 1.0)
    return distance, detach


def rig(tr, px, phase, rows, nock):
    # The left hand supports the shot until the shaft clears the rest.
    hold = 0.6
    knots = [hold, 1.0, 2.0, 3.0]
    stamp = np.maximum(phase, hold)
    r = RotationSpline(knots, Rotation.from_quat(rows[:, 3:7]))(stamp)
    g = PchipInterpolator(knots, rows[:, :3])(stamp)
    scale = PchipInterpolator(np.arange(4), rows[:, 7:10])(phase)
    bow = r.as_matrix() * scale[:, None]
    g += ((bow[0] @ REST) - (bow @ REST)) * (1 - smooth(phase, hold, 1))[:, None]
    d = unit(g[0] + bow[0] @ REST - nock)
    chord = g - DEPTH * bow[:, :, 2]
    reach = (chord[0] - nock) @ d + 1.3
    dist, detach = travel(np.minimum(phase, 1.0), reach)
    flight = nock + dist[:, None] * d
    u = np.maximum(phase - detach, 0.0)
    point = np.where((phase > detach)[:, None], nock + d * reach, flight)
    slack = (point - chord) * (1 - smooth(u, 0.0, 0.28))[:, None]
    vibration = (
        np.sin(u * 19.5)
        * np.exp(-u * 5.7)
        * reach
        * 0.055
        * (1 - smooth(phase, 0.8, 1.5))
    )
    transfer.rig_bow(tr, px, g, r, scale, slack + vibration[:, None] * d)
    for cord in ("Top string", "Bottom string"):
        tr[cord, "scale"][:, [0, 2]] *= 0.45
    return g, bow, flight, d


def hands(actor, world, tr, px, phase, settings, postures, control, g, bow):
    left = Arm(actor, world, "Left", px)
    grip = postures["Left"]
    n = len(phase)
    keys = np.asarray(control["left"])
    seed = draw.arm_pose(keys[:, 0] / STEPS, keys[:, 1:], phase)
    offset = np.tile(np.r_[grip["offset"], 0.0], (n, 1))
    pose, marker = left.fit(
        seed, g, bow[:, :, 1], offset, np.zeros_like(offset), np.ones(n)
    )
    left.write(
        tr,
        pose,
        marker,
        np.tile(grip["curl"], (n, 1)),
        np.tile(grip["angles"][2], (n, 1)),
    )

    right = Arm(actor, world, "Right", px)
    keys = np.asarray(control["right"])
    pose = draw.arm_pose(keys[:, 0] / STEPS, keys[:, 1:], phase)
    pinch = np.asarray(settings["pinch"])
    closed = 1 - smooth(phase, 0.0, 0.34)
    offset = closed[:, None] * pinch[12:15]
    marker = (right.palm + offset) @ right.frame.T
    relaxed = np.asarray(postures["Right"]["angles"][0])
    recoil = smooth(phase, 0.3, 1.0) * (1 - smooth(phase, 2.0, 2.8))
    soft = relaxed * (1.0 + 0.2 * recoil[:, None])
    bends = soft + closed[:, None] * (pinch[:12] - soft)
    right.write(tr, pose, marker, closed[:, None] * postures["Right"]["curl"], bends)


def projectile(tr, px, phase, flight, d, bow, ready):
    up = bow[0, :, 1]
    x = unit(np.cross(d, up))
    orientation = Rotation.from_matrix(np.stack([x, d, np.cross(x, d)], axis=1))
    # Keep the entire length through key 1. Interpolating the length toward
    # zero before that key would make the shaft fly back through the rest.
    hidden = smooth(phase, 1.0, 2.0)
    n = len(phase)
    tr[arrow.ARROW, "translation"] = (1 - hidden[:, None]) * [0.0, arrow.LENGTH, 0.0]
    tr[arrow.ARROW, "rotation"] = np.tile([0.0, 0.0, 0.0, 1.0], (n, 1))
    tr[arrow.ARROW, "scale"] = (phase < 1.0)[:, None] * [
        arrow.RADIAL,
        arrow.LENGTH / (arrow.SHAFT + arrow.TIP),
        arrow.RADIAL,
    ]
    tr[arrow.POINT, "scale"] = np.tile(1 - hidden[:, None], (1, 3))
    tr[arrow.POINT, "translation"] = hidden[:, None] * [0.0, -arrow.TIP, 0.0]
    dest = ready[arrow.NOCK, "translation"][0]
    start = flight / px + tr[stance.ORIGIN, "translation"]
    tr[arrow.NOCK, "translation"] = start + hidden[:, None] * (dest - start)
    q = Rotation.from_quat([orientation.as_quat(), ready[arrow.NOCK, "rotation"][0]])
    tr[arrow.NOCK, "rotation"] = Slerp([0.0, 1.0], q)(hidden).as_quat()


def release(actor, px, name, raw, ready, control):
    t = np.arange(3 * STEPS + 1) / STEPS
    linked = START[name]
    settings = draw.controls()
    first = settings["bow"][linked]
    rows = np.asarray([first, *control["bow"], settings["bow"][0]])
    tr = {k: v[:-1].astype(float) for k, v in raw.items()}
    w = world_matrices(actor, tr)
    nock = np.asarray(settings["nocks"][linked - 4])
    g, bow, flight, d = rig(tr, px, t, rows, nock)
    hands(actor, w, tr, px, t, settings, transfer.controls(), control, g, bow)
    route = 9 + linked * (1 - smooth(t, 2.0, 3.0))
    stance.align(actor, tr, px, route, control["staff"], staff_clock=t)
    projectile(tr, px, t, flight, d, bow, ready)
    return tr


def build(src, dst):
    if dst.resolve() == src.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output for the two shots")
    actor, doc = subset(src, (LOAD, SHOT))
    binary = bytearray(actor.data)
    px = prop_scale(actor, "RobinHood")
    clips = {c["name"]: c for c in doc["animations"]}
    _, ready, _ = read_tracks(actor, clips[LOAD])
    if (arrow.NOCK, "translation") not in ready:
        raise ValueError("Run forest_draw before fitting release")
    data = controls()
    for name in START:
        c = clips[name]
        times, raw, _ = read_tracks(actor, c)
        if (
            len(times) != 3 * STEPS + 2
            or c["extras"]["actionDone"] != 1
            or c["extras"]["loop"]
            or not np.array_equal(
                game_keys(c["extras"], times),
                np.r_[np.arange(4) * STEPS, len(times) - 1],
            )
        ):
            raise ValueError(f"{name} shooting clock or event changed")
        tr = release(actor, px, name, raw, ready, data[name])
        draw.write(actor, doc, binary, c, tr, {}, visibility="STEP")
    draw.pack(doc, binary, dst)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    build(**vars(parser.parse_args()))

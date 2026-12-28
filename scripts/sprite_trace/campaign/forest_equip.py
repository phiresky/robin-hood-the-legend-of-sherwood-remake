"""Fit forest Robin's overhand bow catch and reverse it for stowing."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial.transform import Rotation, Slerp

from carryfit import subset
from fidelity import embedded_frames
from forest_archery import strings
from forest_load import LOAD
from halberd_hands import prop_scale
from pixel_guard import forest_limb, rejected
from pose_matches import signature
from repair_cast import refit, tracks_for
from stock_playback import world_matrices

EQUIP = "TransitionEquipBow"
STOW = "TransitionUnequipBow"
ORDER = {EQUIP: range(10), STOW: range(8, 0, -1)}
STEPS = 48


def curve(points, reach, rotation):
    """Sample each interval separately so a fast catch cannot change adjacent poses."""
    x = np.asarray(points)
    times = x[:, 0]
    out = np.empty((int(times[-1]) + 1, x.shape[1] - 1))
    for k in range(0, len(out) - 1, STEPS):
        block = x[(times >= k) & (times <= k + STEPS)]
        t = block[:, 0] - k
        v = block[:, 1:]
        if t[0] != 0 or t[-1] != STEPS:
            raise ValueError("Missing native pose")
        u = np.arange(STEPS + 1)
        if len(t) > 2:
            y = CubicSpline(t, v)(u)
        else:
            if k == STEPS:
                u = np.asarray(reach)
            if rotation:
                y = Slerp(t, Rotation.from_quat(v))(u).as_quat()
            else:
                y = v[0] + (v[1] - v[0]) * u[:, None] / STEPS
        out[k : k + STEPS + 1] = y
    if rotation:
        out /= np.linalg.norm(out, axis=1)[:, None]
    return out


def motion(a, load, px):
    # Local joint curves fitted to the sixteen views. Additional knots preserve
    # clearance at the hat, forearm, quiver and staff during the overhead swing.
    data = json.loads(Path(__file__).with_suffix(".json").read_text())
    reach = data.pop("reach")
    t = {key: np.tile(v[0], (9 * STEPS + 1, 1)) for key, v in load.items()}
    for key, points in data.items():
        name, path = key.rsplit(" ", 1)
        y = curve(points, reach, path == "rotation")
        if name == "Nock":
            t[name, path] = y
        else:
            t[name, path][: len(y)] = y
    w = world_matrices(a, t)
    g = a.names["LeftGrasp"]
    b = a.names["Bow"]
    for i, m in enumerate(w):
        R = m[b, :3, :3]
        pos = t["Bow", "translation"][i]
        if i >= 2 * STEPS:
            pos[:] = m[g, :3, 3] - R @ forest_limb(i / STEPS) / px
        strings(t, i, R, pos - 8.19 * R[:, 2] / px, t["Nock", "translation"][i], px)
    del t["Nock", "translation"]
    for key, v in load.items():
        t[key][-1] = v[0]
    return t


def segment(t, order, step):
    ids = np.arange(
        order.start * STEPS, order[-1] * STEPS + order.step, order.step * step
    )
    return {
        key: v[np.append(ids, np.repeat(ids[-1], STEPS // step))]
        for key, v in t.items()
    }


def playback(a, steps, px):
    clips = {c.name: c for c in a.a.animations}
    if ("Quiver mount", "translation") not in tracks_for(a, clips[EQUIP]):
        return {}
    if steps != STEPS:
        raise ValueError("Bow equip calibrated for 48 subdivisions")
    t = motion(a, tracks_for(a, clips[LOAD]), px)
    return {name: segment(t, order, 1) for name, order in ORDER.items()}


def run(src, dst, reference):
    if src.name != "RobinHood.glb" or dst.resolve() == reference.resolve():
        raise ValueError("Expected forest Robin and separate output")
    a, _ = subset(src, (*ORDER, LOAD))
    clips = {c.name: c for c in a.a.animations}
    refs = {
        n: embedded_frames(
            Path("CastViewer/assets"), src.stem, clips[n].extras["actionId"]
        )
        for n in (*ORDER, LOAD)
    }
    for name, order in ORDER.items():
        if len(clips[name].extras["frames"]) != len(order):
            raise ValueError(name)
        for i, k in enumerate(order):
            if signature(refs[name], i) != signature(refs[EQUIP], k):
                raise ValueError(f"{name} pose {i} no longer matches equip pose {k}")
    if signature(refs[LOAD], 0) != signature(refs[EQUIP], 9):
        raise ValueError("Bow loading join changed")
    t = motion(a, tracks_for(a, clips[LOAD]), prop_scale(a, src.stem))

    def apply(bank, c, actor, tr, orig):
        tr.update(segment(t, ORDER[c.name], STEPS))

    refit(src, dst, only=set(ORDER), hook=apply)
    bad = rejected(src.stem, reference, dst)
    if bad:
        raise ValueError(bad)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("src", "dst", "reference"):
        p.add_argument(key, type=Path)
    run(**vars(p.parse_args()))

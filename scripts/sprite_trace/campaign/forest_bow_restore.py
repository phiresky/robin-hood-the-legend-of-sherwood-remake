"""Adapt the forest bow clips for the restored gloves, tunic and sling."""

import json
from pathlib import Path

import numpy as np
from archer_restore_reach import reach
from carryfit import subset
from cast_export import game_keys
from forest_archery import HIGH, LEVEL, LOWER, RAISE, SHOT, strings
from forest_carry import ACTIONS
from forest_equip import EQUIP, STEPS, STOW
from forest_load import LOAD, UNLOAD
from forest_wait import IDLE, pin_mounts, pose
from guard_restore_ik import arm, corrections, norm, unit
from halberd import prop_scale
from john_restore_playback import read
from repair_cast import append_track, save, validate
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
from scipy.spatial.transform import Rotation
from stock_playback import world_matrices


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def shift_arm(a, t, w, px, side, shift):
    """Reach with the arm, then use the clavicle for the remaining travel.

    The left grip marker already describes the limb station. Countertranslate
    it in the palm so that the restored glove wraps around that station.
    """
    nodes, x, R, _ = arm(a, side, w, px)
    moved = R.copy()
    turns = reach(x, shift)
    moved[:, :3] = turns @ R[:, :3]
    for node, delta in corrections(nodes, R, moved):
        key = a.nodes[node].name, "rotation"
        t[key] = (Rotation.from_quat(t[key]) * Rotation.from_rotvec(delta)).as_quat()
    segments = np.diff(x, axis=1)
    residue = shift - ((turns @ segments[..., None])[..., 0] - segments).sum(1)
    collar = nodes[0]
    parent = next(i for i, node in enumerate(a.nodes) if collar in node.children)
    key = side + "Shoulder", "translation"
    t[key] = (
        t.get(key, a.nodes[collar].translation)
        + np.linalg.solve(w[:, parent, :3, :3], residue[..., None] / px)[..., 0]
    )
    if side == "Left":
        key = side + "Grasp", "translation"
        t[key] = (
            np.asarray(a.nodes[a.names[key[0]]].translation)
            - np.linalg.solve(w[:, nodes[-1], :3, :3], shift[..., None] / px)[..., 0]
        )


def hand_surface(a, w, px):
    bones = [a.ids.index(a.names["RightCurl1"]), a.ids.index(a.names["RightHand"])]
    ids = np.flatnonzero(np.where(np.isin(a.j, bones), a.w, 0).sum(1) > 0.55)
    slots, indices = np.unique(a.j[ids], return_inverse=True)
    basis = np.zeros((len(ids), len(slots), 4))
    np.add.at(
        basis,
        (np.arange(len(ids))[:, None], indices.reshape(len(ids), 4)),
        a.coords[ids, None, :] * a.w[ids, :, None],
    )
    B = (w[:, np.asarray(a.ids)[slots]] @ a.inv[slots])[:, :, :3]
    xyz = basis.reshape(len(ids), -1) @ B.transpose(1, 3, 0, 2).reshape(
        len(slots) * 4, -1
    )
    return xyz.reshape(len(ids), len(w), 3).transpose(1, 0, 2) * px


def right_shift(a, w, px, name):
    """Fit the restored fingers to the moving nock without steering the shot."""
    arrow = w[:, a.names["ExtractionArrow"]]
    points = hand_surface(a, w, px)
    visible = norm(arrow[:, :3, 1])[:, 0] > 0.01
    if name.startswith(SHOT):
        visible[1:] = False
    ids = np.flatnonzero(visible)
    shift = np.zeros((len(w), 3))
    if not len(ids):
        return shift
    tail = (arrow[ids, :3, 3] - 0.54 * arrow[ids, :3, 1]) * px
    skin = points[ids] - tail[:, None]
    for _ in range(4):
        gap = skin + shift[ids, None]
        distance = norm(gap)[:, :, 0]
        nearest = np.argmin(distance, axis=1)
        p = gap[np.arange(len(ids)), nearest]
        delta = unit(p) * 0.48 - p
        shift[ids] = gaussian_filter1d(shift[ids] + delta, 1, axis=0, mode="nearest")
    first, last = ids[0], ids[-1]
    shift[:first] = smooth(1 + (np.arange(first) - first) / 24)[:, None] * shift[first]
    shift[last:] = smooth(1 - (np.arange(len(w) - last)) / 24)[:, None] * shift[last]
    if name in (LOAD, UNLOAD):
        # The arrow changes sides of the fingertips as it clears the case.
        # These small skin clearances cover the shaft and fletching between
        # the sampled poses. Unload skips a frame, so it has a distinct arc.
        phase = np.arange(len(w))
        if name == UNLOAD:
            phase = 192 - phase
        shift += np.exp(-(((phase[:, None] - 96) / 3) ** 2)) * [-0.27, 0.14, 0.08]
        if name == UNLOAD:
            shift[97] += [0.127, -0.28, 0.22]
            shift[98] += [0.18, -0.15, -0.08]
        shift += np.exp(-(((phase[:, None] - 111) / 3) ** 2)) * [0.27, 0, 0.12]
    return shift


def staff(tr, name, px, fitted):
    """Cubic offsets in staff-local pixels, fitted between the torso and sling studs.

    Each sample records time, x/z displacement at the center, then x/z tilt
    measured 36 pixels further along the shaft. Fit every fourth sample
    against the restored body and quiver, then thin knots to 0.052 px.
    """
    knobs = np.asarray(fitted[name])
    u = np.arange(len(tr["Staff", "rotation"]))
    controls = CubicSpline(knobs[:, 0], knobs[:, 1:])(np.minimum(u, knobs[-1, 0]))
    dx, dz, tx, tz = controls.T
    z = np.zeros(len(u))
    base = Rotation.from_quat(tr["Staff", "rotation"])
    tr["Staff", "translation"] += base.apply(np.c_[dx, z, dz]) / px
    turn = np.c_[tz, z, -tx]
    tr["Staff", "rotation"] = (
        base * Rotation.from_rotvec(unit(turn) * np.arctan(norm(turn) / 36))
    ).as_quat()


def start(t, idle):
    mix = smooth(1 - np.arange(48) / 48)
    for k, target in idle.items():
        values = t[k]
        if k[1] == "rotation":
            delta = Rotation.from_quat(target[0]) * Rotation.from_quat(values[0]).inv()
            values[:48] = (
                Rotation.from_rotvec(mix[:, None] * delta.as_rotvec())
                * Rotation.from_quat(values[:48])
            ).as_quat()
        else:
            values[:48] += mix[:, None] * (target[0] - values[0])
        values[0] = target[0]
    for key in ["Bow", "Top string", "Bottom string"]:
        t[key, "scale"][:48] *= 1 - mix[:, None]
        if key != "Bow":
            origin = t["Bow", "translation"][:48]
            t[key, "translation"][:48] = origin + (
                t[key, "translation"][:48] - origin
            ) * (1 - mix[:, None])


def joins(curves):
    # The return trip skips native poses. Keep the hidden projectile on
    # its authored trajectory rather than reversing a release.
    for target, frame, source, key in [
        (UNLOAD, 0, LOAD, 5),
        (UNLOAD, 1, LOAD, 3),
        (UNLOAD, 2, LOAD, 2),
        (LOAD, 1, UNLOAD, 3),
        (UNLOAD, 4, LOAD, 0),
        (EQUIP, 9, LOAD, 0),
        (SHOT, 3, LOAD, 0),
        (SHOT + "Up", 3, LOAD, 0),
        (SHOT, 0, LOAD, 6),
        (RAISE, 0, LOAD, 6),
        (SHOT + "Up", 0, RAISE, 2),
    ]:
        for track, v in curves[target].items():
            if track[0] == "ExtractionArrow":
                continue
            k = frame * STEPS
            u = curves[source][track][key * STEPS]
            if track[1] == "rotation" and np.dot(v[k], u) < 0:
                u = -u
            delta = u - v[k]
            f = np.maximum(0, 1 - np.abs(np.arange(len(v)) - k) / 4)
            v += delta * smooth(f)[:, None]
            if track[1] == "rotation":
                v /= norm(v)
            v[k] = u


def fold(a, t, px):
    """Unfold against the staff, guide the slack cord over the wrist and past the shin."""
    w = world_matrices(a, t)
    for k in range(1, 184):
        M = w[k, a.names["Bow"]]
        B = M[:3, :3].copy()
        h = M[:3, 3].copy()
        cable = w[k, a.names["Top string"]]
        knot = cable[:3, 3] + 63 * cable[:3, 1] / px
        if k < 96:
            m = smooth((96 - k) / 29)
            B[:, 2] *= 1 - 0.80 * m
            t["Bow", "scale"][k, 2] *= 1 - 0.8 * m
            h += (
                w[k, a.names["Staff"], :3, :3]
                @ np.array([-1.42, 0.0, -0.95])
                * smooth((96 - k) / 5)
                / px
            )
            t["Bow", "translation"][k] = h
        rest = h - 8.19 * B[:, 2] / px
        m = smooth((161 - k) / 15)
        guard = h + (0.72 * B[:, 2] - 1.12 * B[:, 0] * smooth(k / 40)) / px
        knot = (1 - m) * knot + m * guard
        knot += B @ np.array([3.8, 15.2, 7.51]) * np.exp(-(((k - 150) / 11) ** 2)) / px
        strings(t, k, B, rest, knot, px)
    for k in range(370, 399):
        b = w[k, a.names["Bow"]]
        line = w[k, a.names["Bottom string"]]
        knot = line[:3, 3] + 63 * line[:3, 1] / px
        knot[2] += 0.58 * np.exp(-(((k - 384) / 5) ** 2)) / px
        strings(t, k, b[:3, :3], b[:3, 3] - 8.19 * b[:3, 2] / px, knot, px)
    for key in ("Top string", "Bottom string"):
        t[key, "scale"][1:48, 0] *= smooth(np.arange(1, 48) / 48)
        t[key, "scale"][1:48, 2] *= smooth(np.arange(1, 48) / 48)


def solve(a, curves, px, idle):
    """Update just the ten full-rate forest clips on an already pinned actor.

    Supply the waiting pose from forest_wait.pose. Use LOAD frame zero for
    the shared end of ExtractingArrowBow and StandingUpBow in later passes.
    The unequip clip ends one native pose before the waiting pose.
    """
    for name in sorted(ACTIONS):
        tr = curves[name]
        count = {
            EQUIP: 10,
            STOW: 8,
            LOAD: 7,
            UNLOAD: 5,
            RAISE: 3,
            LOWER: 3,
            HIGH: 1,
            LEVEL: 1,
            SHOT: 4,
            SHOT + "Up": 4,
        }[name]
        if len(tr["Bow", "rotation"]) != (count - 1) * STEPS + 2:
            raise ValueError(f"{name} requires the original full-rate forest curves")
        curves[name] = {key: values.astype(float) for key, values in tr.items()}
    fitted = json.loads(Path(__file__).with_suffix(".json").read_text())
    for name in (EQUIP, LOAD, UNLOAD, RAISE, SHOT, SHOT + "Up"):
        t = curves[name]
        staff(t, name, px, fitted)
        if name == EQUIP:
            start(t, idle)
            fold(a, t, px)
        w = world_matrices(a, t)
        left = (
            unit(w[:, a.names["LeftHand"], :3, :3].transpose(0, 2, 1)).transpose(
                0, 2, 1
            )
            @ np.array([-0.44, 0.55, 0.69])
            * 1.72
        )
        if name == EQUIP:
            left *= smooth((np.arange(len(w)) - 63) / 26)[:, None]
        shift_arm(a, t, w, px, "Left", left)
        shift_arm(a, t, w, px, "Right", right_shift(a, w, px, name))
    joins(curves)
    for name, base, index in [
        (STOW, EQUIP, np.arange(8 * STEPS, STEPS - 1, -1)),
        (LOWER, RAISE, np.arange(2 * STEPS, -1, -1)),
        (LEVEL, RAISE, [0]),
        (HIGH, RAISE, [2 * STEPS]),
    ]:
        for key, v in curves[base].items():
            curves[name][key] = v[np.r_[index, index[-1]]].copy()
    for name, tr in curves.items():
        if name not in ACTIONS:
            continue
        for key, v in tr.items():
            tr[key] = validate(v, key[1], len(v) - 1, False)


def build(src, dst, pin=False):
    """Use --pin once only on models with the original stud placement."""
    a, d = subset(src, ())
    px = prop_scale(a, "RobinHood")
    if pin:
        pin_mounts(a, d, px)
    clips = {c["name"]: c for c in d["animations"]}
    idle = pose(a, clips[IDLE], px)
    curves = {}
    for name in sorted(ACTIONS):
        times, curves[name], _ = read(a, clips[name])
        native = game_keys(clips[name]["extras"], times)
        if not np.array_equal(native[:-1], np.arange(len(native) - 1) * STEPS):
            raise ValueError(f"{name} native keys moved")
    solve(a, curves, px, idle)
    binary = bytearray(a.data)
    for n, tr in curves.items():
        for (node, path), v in tr.items():
            append_track(d, binary, clips[n], (a.names[node], path), v)
    save(dst, d, binary)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument(
        "--pin",
        action="store_true",
        help="Apply the waiting rig's stud change to an unpinned model.",
    )
    build(**vars(parser.parse_args()))

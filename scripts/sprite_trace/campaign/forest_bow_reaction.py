"""Adapt forest Robin's bow extraction and forward death clips to his restored hands and sling.

Run after forest_bow_restore. For a single-pass build with uncompressed input
curves, provide the newly solved TransitionLoadingBow curves to apply(). Other
motions still use their original samplers. The two studs must already be pinned.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from carryfit import subset
from cast_export import game_keys
from forest_archery import strings
from forest_bow_restore import shift_arm, smooth, staff
from forest_load import LOAD
from forest_pull import ACTION as PULL
from forest_pull import ARROW, visibility
from forest_sling import quiver
from guard_restore_ik import apply as rotate_points
from guard_restore_ik import exp, unit
from guard_restore_playback import read_tracks, write_tracks
from halberd import prop_scale
from repair_cast import append_track, save, validate
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial.transform import Rotation, Slerp
from stock_playback import world_matrices

DIE = "DyingBow"
DEAD = "BeingDeadBow"
ACTIONS = (PULL, DIE, DEAD)
STEPS = 48
CONTACT = 11193
GEAR = ("Staff", "Bow", "Top string", "Bottom string", ARROW, "Quiver mount")


def fits():
    return json.loads(Path(__file__).with_suffix(".json").read_text())


def normal(m):
    return m / np.linalg.norm(m, axis=-2, keepdims=True)


def pin(a, w, px, vertex):
    mat = (w[:, np.asarray(a.ids)[a.j[vertex]]] @ a.inv[a.j[vertex]])[:, :, :3]
    return np.einsum("nkij,k,j->ni", mat, a.w[vertex], a.coords[vertex]) * px


def pull(a, t, px, ready, fitted):
    """Keep the arrowhead seated in one left shoulder vertex until the catch."""
    if len(t[ARROW, "translation"]) != 434:
        raise ValueError("Expected forest extraction with 48 samples per interval")
    t = {k: v.astype(float) for k, v in t.items()}
    staff(t, PULL, px, fitted)
    w = world_matrices(a, t)
    R = unit(w[:, a.names["LeftHand"], :3, :3].transpose(0, 2, 1)).transpose(0, 2, 1)
    shift_arm(a, t, w, px, "Left", R @ np.array([-0.44, 0.55, 0.69]) * 1.72)
    w = world_matrices(a, t)
    f = np.arange(len(w)) / 48
    arrow = w[:, a.names[ARROW]]
    axis = arrow[:, :3, 1]
    anchor = pin(a, w, px, CONTACT)
    end = anchor[240] + axis[240] * 1.3
    shift = end - arrow[240, :3, 3] * px
    move = (smooth((f - 4) / 0.86) * smooth((6 - f) / 0.90))[:, None] * shift
    # Lift the arrow clear of the cheek as Robin brings the elbow out.
    move += smooth(1 - np.abs(f - 5.34) / 0.34)[:, None] * [-1.3, -1.7, 1.3]
    B = w[:, a.names["RightHand"], :3, :3] * 100
    palm = (
        B
        @ np.array([0.59, 0.66, 0.95])
        * (smooth((f - 4.2) / 0.67) * smooth((8.5 - f) / 0.48))[:, None]
    )
    shift_arm(a, t, w, px, "Right", move + palm)
    # Offset the restored glove around the shaft without changing the
    # right grip marker or the forward velocity of the discarded arrow.
    key = "RightGrasp", "translation"
    t[key] = (
        a.nodes[a.names["RightGrasp"]].translation
        - np.linalg.solve(B, palm[..., None] * 100 / px)[..., 0]
    )
    v = t[ARROW, "translation"]
    v[240:] += move[240:] / px
    # Axes triangulated from bright fletching and the thin shaft in 16 views.
    # Images 3 and 4 revisit poses 1 and 0 during the initial recoil.
    directions = [[0.51, -0.5, -0.70], [-0.17, -0.56, -0.81], [-0.24, -0.54, -0.81]]
    curve = unit(
        PchipInterpolator(np.arange(6), directions + directions[1::-1] + [axis[240]])(
            f[:240]
        )
    )
    v[:240] = (anchor[:240] + curve * 1.3) / px
    q = t[ARROW, "rotation"]
    current = axis[:240]
    turn = Rotation.from_quat(
        np.c_[np.cross(current, curve), 1 + (current * curve).sum(1)]
    )
    q[:240] = (turn * Rotation.from_quat(q[:240])).as_quat()
    for key, v in t.items():
        v[144] = v[48]
        v[192] = v[0]
        if key[0] != ARROW and key in ready:
            v[432:] = ready[key][0]
        t[key] = validate(v, key[1], len(v) - 1, False)
    return t


def mat(q):
    return Rotation.from_quat(q).as_matrix()


def quat(m):
    return Rotation.from_matrix(m).as_quat()


def skeleton(a, rows, ready, x):
    """Preserve native body poses and match the gripping fingers to the load pose."""
    curves = {}
    for key, v in ready.items():
        name, p = key
        if name in GEAR:
            continue
        if name == "LeftGrasp" or name.startswith("LeftCurl"):
            values = np.tile(v[:1], (len(rows), 1))
        else:
            bind = getattr(a.nodes[a.names[name]], p)
            if bind is None:
                bind = {
                    "rotation": [0, 0, 0, 1],
                    "translation": [0, 0, 0],
                    "scale": [1, 1, 1],
                }[p]
            values = np.stack([r[key][idx] if key in r else bind for r, idx in rows])
        u = np.arange(len(rows))
        if p == "rotation":
            curves[key] = Slerp(u, Rotation.from_quat(values))(x).as_quat()
        else:
            curves[key] = PchipInterpolator(u, values)(x)
    return curves


def mount(a, ready, px):
    w = world_matrices(a, {k: v[:1] for k, v in ready.items()})[0]
    s = w[a.names["Spine"]]
    g = normal(s[:3, :3]).T
    staff = w[a.names["Staff"]]
    q, _ = quiver(a, w, px)
    mid = g @ (q[[798, 832]].mean(0) - s[:3, 3] * px)
    pos = g @ (staff[:3, 3] - s[:3, 3]) * px
    rot = g @ staff[:3, :3]
    b = normal(w[a.names["LeftHand"], :3, :3]).T @ w[a.names["Bow"], :3, :3]
    return mid, pos, rot, b


def motion(a, name, rows, ready, x, px, data):
    """Replay fitted left arm and stowed gear against the restored body.

    Quiver and staff controls are offsets in spine coordinates, in sprite
    pixels and radians. Each moves around the actual fitted load stance.
    The local arm rotations include elbow and wrist clearance for both the
    limbs and the cord. The bow still follows the live hand through the fall.
    """
    t = skeleton(a, rows, ready, x)
    mid, pos, rot, b = mount(a, ready, px)
    values = np.asarray(data["carry"])
    if values.shape != ((len(rows) - 1) * 4 + 1, 14):
        raise ValueError(f"{name} carry fit has the wrong sample count")
    v = CubicSpline(np.arange(len(values)) / 4, values)(x)
    for node in ("LeftArm", "LeftForeArm", "LeftHand"):
        q = Rotation.from_quat(data[node])
        if len(q) != len(x):
            raise ValueError(f"{name} arm fit has the wrong sample count")
        t[node, "rotation"] = q.as_quat()
    # Turn the staff past the folded elbow as Robin drops onto his front.
    tilt = rot[:, 0] * (-0.115 * smooth((x * 16 - 102) / 10))[:, None]
    v[:, 10:13] = Rotation.from_matrix(exp(v[:, 10:13]) @ exp(tilt)).as_rotvec()
    qrot = exp(v[:, 4:7])
    qoff = v[:, 1:4] + mid - rotate_points(qrot, np.broadcast_to(mid, (len(v), 3)))
    key = "Quiver mount", "translation"
    t[key] = qoff * (100 / px) + rotate_points(
        qrot, np.broadcast_to(ready[key][0], (len(v), 3))
    )
    key = "Quiver mount", "rotation"
    t[key] = quat(qrot @ mat(ready[key][0]))
    t["Hips", "translation"][:, 1] += v[:, 13] * 100 / px
    w = world_matrices(a, t)
    s = w[:, a.names["Spine"]]
    A = normal(s[:, :3, :3])
    t["Staff", "rotation"] = quat(A @ exp(v[:, 10:13]) @ rot)
    t["Staff", "translation"] = s[:, :3, 3] + rotate_points(A, pos + v[:, 7:10]) / px
    t["Staff", "scale"] = np.ones((len(v), 3))
    hand = normal(w[:, a.names["LeftHand"], :3, :3])
    B = hand @ exp(normal(b)[:, 1] * v[:, 0:1]) @ b
    g = w[:, a.names["LeftGrasp"], :3, 3]
    t["Bow", "rotation"] = quat(normal(B))
    t["Bow", "scale"] = np.linalg.norm(B, axis=1)
    t["Bow", "translation"] = g
    for node in ("Top string", "Bottom string"):
        for p in ("rotation", "scale", "translation"):
            t[node, p] = np.zeros((len(x), 4 if p == "rotation" else 3))
    for k, M in enumerate(B):
        knot = g[k] - 8.19 * M[:, 2] / px
        strings(t, k, M, knot, knot, px)
    return t


def clock(extras, times):
    """Densify between visible poses, preserving every old key and the final hold."""
    old = game_keys(extras, times)
    if old[-2] != len(times) - 2:
        raise ValueError("Expected one hold after the last visible pose")
    frame = np.arange(len(old) - 1) * STEPS
    ix = np.rint(np.interp(times[:-1], times[old[:-1]], frame)).astype(int)
    out = np.r_[
        np.interp(np.arange(frame[-1] + 1), frame, times[old[:-1]]), times[-1]
    ].astype("<f4")
    if len(set(ix)) != len(ix) or np.max(np.abs(out[ix] - times[:-1])) > 2.0e-6:
        raise ValueError("Unexpected intermediate forest bow times")
    out[ix] = times[:-1]
    if not np.all(np.diff(out) > 0) or not np.array_equal(
        out[game_keys(extras, out)], times[old]
    ):
        raise ValueError("Forest bow clock drift")
    return out, old[:-1]


def solve(a, clips, px, ready):
    """Return new times and curves for the three reactions, keyed by action name."""
    if ("LeftGrasp", "translation") not in ready or not 34.44 < px < 34.47:
        raise ValueError("Expected the restored loading pose on forest Robin")
    fitted = fits()
    times = {}
    keys = {}
    tracks = {}
    for name in ACTIONS:
        c = clips[name]
        old, tr, _ = read_tracks(a, c)
        times[name], keys[name] = clock(c["extras"], old)
        tracks[name] = tr
    if len(times[PULL]) != 434:
        raise ValueError("Unexpected forest extraction length")
    pulls = pull(a, tracks[PULL], px, ready, fitted)
    death = [(tracks[DIE], k) for k in keys[DIE]]
    x = np.arange((len(death) - 1) * STEPS + 1) / STEPS
    poses = motion(a, DIE, death, ready, x, px, fitted[DIE])
    output = {PULL: (times[PULL], pulls)}
    for name, indices in ((DIE, slice(None)), (DEAD, slice(-1, None))):
        t = {key: v[indices].copy() for key, v in poses.items()}
        if set(tracks[name]) - set(t):
            raise ValueError(f"{name} has unexpected channels")
        for key, v in t.items():
            t[key] = validate(
                np.vstack([v, v[-1]]), key[1], len(times[name]) - 1, False
            )
        output[name] = (times[name], t)
    return output


def apply(a, d, binary, ready):
    clips = {c["name"]: c for c in d["animations"]}
    for name, (times, t) in solve(a, clips, prop_scale(a, "RobinHood"), ready).items():
        c = clips[name]
        old, original, _ = read_tracks(a, c)
        if len(times) == len(old):
            for (node, path), v in t.items():
                append_track(d, binary, c, (a.names[node], path), v)
        else:
            write_tracks(a, d, binary, c, old, original, times, t)
    visibility(a, clips[PULL])


def build(src, dst):
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output file")
    a, d = subset(src, ())
    binary = bytearray(a.data)
    load = next(c for c in d["animations"] if c["name"] == LOAD)
    ready = read_tracks(a, load)[1]
    apply(a, d, binary, ready)
    save(dst, d, binary)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    build(**vars(p.parse_args()))

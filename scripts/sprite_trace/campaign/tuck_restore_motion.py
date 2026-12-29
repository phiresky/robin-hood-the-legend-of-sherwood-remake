"""Retarget Tuck’s repeated strikes and align his arms with robe and mace.

Run on the restored Tuck posture fit. Only local rotation curves are changed.
All weapon offsets, clip timing, skinned vertices and materials remain intact.
"""

import argparse
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.spatial.transform import Rotation

from carryfit import subset
from repair_cast import save
from soldier_restore_arms import norm, unit
from tuck_restore import NAME, check, timeline, write_track
from tuck_restore_clearance import clear
from tuck_restore_guides import guides
from tuck_restore_hand import BASIS, SIDES
from tuck_restore_ik import setup, solve
from tuck_restore_posture import px


def body(a, w, angles):
    """Share the swing along the spine, preserving the planted pelvis and feet."""
    b = a.transforms()

    def world(name):
        i = a.names[name]
        return w[:, i, :3, :3] @ np.linalg.inv(b[i, :3, :3])

    def blend(A, B, t):
        return (
            A
            @ Rotation.from_rotvec(
                t * Rotation.from_matrix(np.swapaxes(A, 1, 2) @ B).as_rotvec()
            ).as_matrix()
        )

    facing = Rotation.from_euler("YXZ", angles, degrees=True).as_matrix()
    gaze = angles.copy().astype(float)
    gaze[:, 0] *= 0.36
    gaze[:, 1] = gaze[:, 1] * 0.61 - 4
    gaze[:, 2] *= 0.48
    head = Rotation.from_euler("YXZ", gaze, degrees=True).as_matrix()
    base = world("Hips")
    out = w.copy()

    def turn(parent, orientation=None):
        j = a.names[parent]
        if orientation is not None:
            out[:, j, :3, :3] = orientation @ b[j, :3, :3]
        delta = out[:, j, :3, :3] @ np.linalg.inv(w[:, j, :3, :3])
        for child in a.nodes[j].children:
            out[:, child, :3, 3] = (
                out[:, j, :3, 3]
                + (delta @ (w[:, child, :3, 3] - w[:, j, :3, 3])[:, :, None])[:, :, 0]
            )
            out[:, child, :3, :3] = delta @ w[:, child, :3, :3]

    turn("Spine02", blend(base, facing, 0.67))
    turn("Spine01", blend(base, facing, 0.82))
    turn("Spine", facing)
    turn("neck", head)
    turn("Head")
    for side in SIDES:
        turn(side + "Shoulder")
    # Eating and ale use hand guides alone.
    out[~angles.any(1)] = w[~angles.any(1)]
    return out


def align(v, z):
    x = unit(v)
    y = unit(z)
    axis = np.cross(x, y)
    # Use an arbitrary normal for a 180 degree turn.
    flip = (norm(axis) < 1.0e-8) & ((x * y).sum(-1) < 0)
    if np.any(flip):
        axis[flip] = np.cross(x[flip], np.eye(3)[np.argmin(np.abs(x[flip]), axis=1)])
    angle = np.arctan2(norm(np.cross(x, y)), (x * y).sum(-1))
    return Rotation.from_rotvec(unit(axis) * angle[:, None]).as_matrix()


def seed(a, w, goals, tip):
    """Start the two-link arm solve with the elbow outside the torso."""
    b = a.transforms()
    p = px(a)
    out = w.copy()
    for i, side in enumerate(SIDES):
        j, e, h = [a.names[side + x] for x in ("Arm", "ForeArm", "Hand")]
        sh = a.names[side + "Shoulder"]
        S, L, U = b[[j, e, h], :3, 3] * p
        arm = out[:, j, :3, 3] * p
        shoulder = w[:, sh, :3, :3] @ np.linalg.inv(b[sh, :3, :3])
        u = goals[:, i] - arm
        D = norm(u).clip(6, 17) - 1
        direction = unit(u)
        r = (D * D + norm(L - S) ** 2 - norm(U - L) ** 2) / (2 * D)
        spread = np.sqrt(np.maximum(0.1, norm(L - S) ** 2 - r * r))
        pref = shoulder @ np.array([0.86 if i else -0.86, -0.78, 0.0])
        pole = unit(pref - (direction * pref).sum(-1)[:, None] * direction)
        elbow = arm + direction * r[:, None] + pole * spread[:, None]
        A = align(shoulder @ (L - S), elbow - arm) @ shoulder
        E = align(A @ (U - L), goals[:, i] - elbow) @ A
        H = E.copy()
        if not i:
            held = norm(w[:, a.names["Mace"], :3, 1]) > 0.5
            H[held] = align(E[held] @ BASIS[:, 2], tip[held] - goals[held, 0]) @ E[held]
        for node, rot in zip([j, e, h], [A, E, H]):
            out[:, node, :3, :3] = rot @ b[node, :3, :3]
        out[:, e, :3, 3] = out[:, j, :3, 3] + A @ (L - S) / p
        out[:, h, :3, 3] = out[:, e, :3, 3] + E @ (U - L) / p
    return out


def solve_strikes(a, m, spans):
    idx, angles, targets = guides(spans)
    w = m[idx]
    j = a.names["Mace"]
    tip = w[:, j, :3, 3] * px(a) + 8.85 * w[:, j, :3, 1]
    out = seed(a, body(a, w, angles), targets, tip)
    data = setup(a, out, {}, px(a))
    # Add the projecting lip and bottom of the bell sleeve.
    data["sleeve"] = np.concatenate(
        [
            data["sleeve"],
            np.array(
                [
                    [[-18.15, 25.32, 3.40, 0.73], [-16.11, 21.5, 3.2, 1.52]],
                    [[18.15, 25.32, 2.98, 0.73], [16.11, 21.5, 2.78, 1.52]],
                ]
            ),
        ],
        axis=1,
    )
    data["mace"] = targets[:, 0]
    data["axis"] = (tip - targets[:, 0]) / 8.85
    links = []
    for sl in spans.values():
        sub = np.flatnonzero((idx >= sl.start) & (idx < sl.stop))
        links.extend(pairwise(sub))
    data["links"] = np.array(links)
    obs = np.concatenate([targets, np.full((*targets.shape[:2], 1), 3.0)], axis=-1)
    A, E, H = solve(data, (obs, None, None))
    b = a.transforms()
    for i, side in enumerate(SIDES):
        j, e, h = [a.names[side + x] for x in ("Arm", "ForeArm", "Hand")]
        for node, rot in zip([j, e, h], [A, E, H]):
            out[:, node, :3, :3] = rot[:, i] @ b[node, :3, :3]
    motion = m.copy()
    motion[idx] = out
    return motion, np.isin(np.arange(len(m)), idx)


def export(a, d, spans, poses, active, dst):
    binary = bytearray(a.data)
    nodes = [
        ("Spine02", "Hips"),
        ("Spine01", "Spine02"),
        ("Spine", "Spine01"),
        ("neck", "Spine"),
    ]
    for side in SIDES:
        nodes.extend(
            [
                (side + k, side + l)
                for k, l in [
                    ("Arm", "Shoulder"),
                    ("ForeArm", "Arm"),
                    ("Hand", "ForeArm"),
                ]
            ]
        )
    for name, parent in nodes:
        i = a.names[name]
        r = np.linalg.solve(poses[:, a.names[parent], :3, :3], poses[:, i, :3, :3])
        q = Rotation.from_matrix(r).as_quat()
        write_track(d, binary, i, "rotation", q, spans, act=active)
    dst.parent.mkdir(exist_ok=True, parents=True)
    save(dst, d, binary)


def build(src, dst, samples=24):
    if src.name != NAME + ".glb" or dst.name != src.name or samples < 1:
        raise ValueError("Expected Friar Tuck.glb and a positive sample count")
    if src.resolve() == dst.resolve() or dst.exists() and dst.samefile(src):
        raise ValueError("Use a separate output directory")
    a, d = subset(src, ("",))
    if (
        len(a.v) != 34384
        or len(a.ids) != 34
        or not {"RightGrasp", "LeftDrape", "RightDrape"}.issubset(a.names)
    ):
        raise ValueError("Expected the restored Tuck posture fit")
    w, spans = timeline(a)
    if len(w) != 726:
        raise ValueError("Expected Tuck’s 726 native keys")
    poses, active = solve_strikes(a, w, spans)
    active |= clear(a, poses, spans)
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / dst.name
        export(a, d, spans, poses, active, staged)
        check(staged, a, px(a), samples)
        staged.replace(dst)
    print(
        f"Tuck refined {np.count_nonzero(active)} keys and checked {len(w)*samples} poses"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("src", type=Path)
    p.add_argument("dst", type=Path)
    p.add_argument("--samples", type=int, default=24)
    torch.set_num_threads(1)
    build(**vars(p.parse_args()))

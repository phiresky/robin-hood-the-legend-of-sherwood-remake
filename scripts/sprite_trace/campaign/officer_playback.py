"""Preserve officer sword contact between native poses in ordinary glTF viewers.

A sword in the case must slide along its axis until the point exits. In the
open it follows a grip marker, while independent interpolation on a blade and
a rotating arm would let the hilt drift. Insert only the samples needed for
that motion. Every native timestamp and its sampled channels remain intact.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from carryfit import subset
from cast_export import game_keys
from guard_restore_hand import palm_frame
from guard_restore_ik import (
    advance,
    apply,
    arm,
    clearance,
    corrections,
    exp,
    grip_system,
    norm,
    regularize,
    transpose,
    turn,
    unit,
)
from guard_restore_playback import insert, midpoint, read_tracks, write_tracks
from officer_gear import guard_seat, rotation, schedule
from repair_cast import save
from stock_playback import world_matrices


def palm_axis(a):
    w = a.transforms()[a.names["RightHand"]]
    return unit(np.linalg.solve(w[:3, :3], palm_frame("Right")[:, 2])[None])[0]


def measure(a, w, px):
    H = a.names["RightHand"]
    S = a.names["Sword"]
    M = a.names["RightGrasp"]
    mat = w[:, S]
    axis = palm_axis(a)
    direction = unit(mat[:, :3, 1])
    handaxis = unit(w[:, H, :3, :3] @ axis)
    turnerr = np.degrees(norm(turn(direction, handaxis)))[:, 0]
    distance = (w[:, M, :3, 3] - mat[:, :3, 3]) * px
    pos = norm(distance)[:, 0]
    tip = norm(distance + 27.6 * (handaxis - direction))[:, 0]
    return np.column_stack([pos, turnerr, tip])


def intermediates(a, px, c, original, times, interpolation, limit=6):
    """Align the sword with both the hand and case between native keyframes."""
    tr = original
    held = schedule(c, tr)
    if not np.any(held):
        return times, tr
    active = np.r_[held, held[0 if c["extras"]["loop"] else -1]] > 0.96
    seat = guard_seat(c)
    level = np.r_[seat, seat[0 if c["extras"]["loop"] else -1]]
    axis = palm_axis(a)
    for step in range(limit):
        grip = active[1:] & active[:-1]
        if not grip.any():
            break
        middle = {
            k: midpoint(v, k[1] == "rotation", interpolation[k]) for k, v in tr.items()
        }
        w = world_matrices(a, middle)
        wrist = a.names["RightHand"]
        S = a.names["Sword"]
        M = a.names["RightGrasp"]
        case = w[:, a.names["Scabbard"]]
        sword = w[:, S]
        r = Rotation.from_quat(middle["Sword", "rotation"]).as_matrix()
        target = sword[:, :3, 3] * px
        p = w[:, M, :3, 3] * px
        u = unit(w[:, wrist, :3, :3] @ axis)
        # The draw passes through one additional pose with the point just
        # beyond the mouth of the case. Its two new intervals then follow
        # different constraints, sliding and freely swinging respectively.
        if step == 0:
            limited = (
                (np.maximum(level[1:], level[:-1]) >= 8)
                & (np.minimum(level[1:], level[:-1]) == 0.0)
                & grip
            )
        else:
            limited = np.zeros(len(grip), bool)
        sliding = (level[1:] > 0) & (level[:-1] > 0) & grip
        guide = sliding | limited
        depth = np.where(
            limited, 27.75, np.where(sliding, (level[1:] + level[:-1]) * 0.5, 0.0)
        )
        if guide.any():
            q = rotation(case[guide])
            target[guide] = case[guide, :3, 3] * px + q[:, :, 1] * depth[guide, None]
            r[guide] = q @ np.diag([-1.0, -1.0, 1.0])
            middle["Sword", "scale"][guide] = 1.0
        direction = r[:, :, 1].copy()
        drift = norm(p - target)[:, 0]
        angle = norm(turn(u, direction))[:, 0]
        tip = norm(p - target + (u - direction) * 27.6)[:, 0]
        needed = (drift > 0.048) | (angle > np.deg2rad(0.62)) | (tip > 0.23) | limited
        selected = needed & grip
        if not selected.any():
            break
        keys = np.flatnonzero(selected)
        # Re-pose large hand arcs before attaching the blade. Keep smaller natural arcs.
        changes = np.flatnonzero(
            selected & (guide | ((step < 2) & ((drift > 0.68) | (angle > 0.105))))
        )
        if len(changes):
            m = w[changes]
            goals = target[changes]
            dirs = direction[changes]
            nodes, anchors, bases, rest = arm(a, "Right", m, px)
            center = apply(transpose(bases[:, 3]), p[changes] - anchors[:, 3])
            seg = np.empty_like(anchors)
            seg[:, :-1] = apply(transpose(bases[:, :-1]), np.diff(anchors, axis=1))
            seg[:, 3] = center
            pose = bases.copy()
            plane = np.eye(3) - dirs[:, :, None] * dirs[:, None, :]
            locked = guide[changes]
            zero = np.zeros((len(pose) - 1, 12))
            if step < 2:
                weights = np.repeat([14.0, 1.6, 1.1, 0.9], 3)
                for i in range(34 if step == 0 else 17):
                    ext, off, miss, J, g = grip_system(
                        pose, seg, anchors, goals, dirs, axis, plane
                    )
                    blocks = np.tile(np.diag(weights + 1.0), (len(pose), 1, 1))
                    rhs = np.zeros((len(pose), 12))
                    regularize(
                        blocks,
                        rhs,
                        pose,
                        bases,
                        ext,
                        rest,
                        unit(seg[:, 2]),
                        zero,
                        weights,
                    )
                    clearance(blocks, rhs, pose, ext, off, miss, dirs)
                    gain = 4.5 if i < 9 else 19.0
                    J[:, 3:] *= 2
                    g[:, 3:] *= 2
                    jt = transpose(J) * gain
                    blocks += jt @ J
                    rhs += apply(jt, g)
                    pose = advance(pose, blocks, rhs, zero, 0.22, 0.59)
            if locked.any():
                subset = pose[locked]
                segments = seg[locked]
                hold = np.flatnonzero(locked)
                blank = np.zeros((len(hold) - 1, 12))
                for _ in range(10):
                    ext, off, miss, J, g = grip_system(
                        subset,
                        segments,
                        anchors[locked],
                        goals[locked],
                        dirs[locked],
                        axis,
                        plane[locked],
                    )
                    jt = transpose(J)
                    block = jt @ J + 0.0001 * np.eye(12)
                    subset = advance(subset, block, apply(jt, g), blank, 0.17, 0.98)
                pose[locked] = subset
            for node, delta in corrections(nodes, bases, pose):
                key = (a.nodes[node].name, "rotation")
                values = middle[key]
                values[changes] = (
                    Rotation.from_quat(values[changes]) * Rotation.from_rotvec(delta)
                ).as_quat()
            p[changes] = anchors[:, 0] + apply(pose, seg).sum(1)
            u[changes] = pose[:, 3] @ axis
        q = exp(turn(direction[keys], u[keys])) @ r[keys]
        middle["Sword", "rotation"][keys] = Rotation.from_matrix(q).as_quat()
        middle["Sword", "translation"][keys] = p[keys] / px
        tr = {k: insert(v, middle[k], selected) for k, v in tr.items()}
        active = insert(active, grip, selected)
        level = insert(level, depth, selected)
        times = insert(times, (times[1:] + times[:-1]) * 0.5, selected)
    return times, tr


def play(path, px, dst):
    """Update each clip's shared sampling clock without changing its duration."""
    a, d = subset(path, ())
    data = bytearray(a.data)
    total = 0
    for c in d["animations"]:
        times, tr, interp = read_tracks(a, c)
        clock, keyed = intermediates(a, px, c, tr, times, interp)
        native = game_keys(c["extras"], clock)
        if not np.array_equal(clock[native], times):
            raise ValueError("Native clock changed")
        total += write_tracks(a, d, data, c, times, tr, clock, keyed)
    save(dst, d, data)
    return total

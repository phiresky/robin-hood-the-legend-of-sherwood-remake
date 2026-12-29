"""Fit the carried shield on the restored Soldier A playback GLB.

Run this from output/cast after soldier_restore and leg_posture. Pass the
restored Soldier A.glb and a separate output path. The left arm carries the
shield. This pass only adjusts the sword when fully seated in the scabbard.
Distances use native sprite pixels. The VTK package is needed to check the
rigid parts before publishing the animation bank.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import torch
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation

from batches import height, reference_height
from carryfit import subset
from cast_export import export
from hand_intersections import HandSurfaces
from repair_cast import append_track, save, tracks_for, validate
from shield_fit import GRIP
from soldier_restore_arms import dot, norm, rotations, timeline, unit
from stock_playback import sample_tracks, world_matrices


class Motion:
    """Gather the fitted dense timeline and rigid prop transforms once."""

    def __init__(self, a):
        self.actor = a
        self.scale = height("Soldier A00") / reference_height(
            a.a.asset.extras, np.ptp(a.v[:, 1])
        )
        self.w, self.spans, self.links, self.frames, closed = timeline(a, "Soldier A")
        if np.any(closed.max(0) < 0.1):
            raise ValueError("Missing grasp curves")
        closed /= closed.max(0)
        self.joints = self.w[:, :, :3, 3] * self.scale
        self.board, self.blade, self.sheath = [
            self.w[:, a.names[key], :3, :3] for key in ("Shield", "Sword", "Scabbard")
        ]
        self.center, self.hilt, self.socket = [
            self.joints[:, a.names[key]] for key in ("Shield", "Sword", "Scabbard")
        ]
        self.held = (closed[:, 1] > 0.95) & (norm(self.board[:, :, 2]) > 0.95)
        self.parked = seated(
            self.hilt, self.blade, self.socket, self.sheath, closed[:, 0]
        )


def seated(hilt, blade, socket, sheath, curl):
    """The crossguard sits at the mouth, with the two local Y axes opposed."""
    crossguard = hilt + blade[:, :, 1] * 3.83
    return (
        (norm(crossguard - socket) < 0.20)
        & (norm(blade[:, :, 1] + sheath[:, :, 1]) < 0.15)
        & (norm(sheath[:, :, 1]) > 0.9)
        & (curl < 0.05)
    )


def board_dist(v):
    """Broad phase for the back, rim and pointed base of the board."""
    x, y, z = v.transpose(2, 0, 1)
    u = abs(x)
    return np.maximum.reduce(
        [
            u - 9.83,
            y - 12.47,
            (u * 0.813 - y * 0.582 - 8.6),
            (u * 0.94 - y * 0.343 - 9.28),
            abs(z - 1.91) - 0.42,
        ]
    )


def centers(m):
    """Approximate the helmet, hand and limbs between tracked joints."""
    a, w, J, scale = m.actor, m.w, m.joints, m.scale
    result = []
    sizes = []

    def point(k):
        return J[:, a.names[k]]

    def insert(v, r):
        result.append(v)
        sizes.append(r)

    insert(0.42 * point("Head") + 0.58 * point("head_end"), 4.35)
    insert(point("LeftShoulder"), 4.52)
    insert(0.5 * (point("RightHand") + point("RightForeArm")), 2.69)
    insert(0.5 * (point("RightForeArm") + point("RightArm")), 3.16)
    for tip in ("RightCurl2", "RightCurl3"):
        joint = a.ids.index(a.names[tip])
        ids = (a.w * (a.j == joint)).sum(1) > 0.38
        if not ids.any():
            raise ValueError(f"No skinned fingers at {tip}")
        h = np.zeros((len(a.ids), 4))
        np.add.at(h, a.j[ids], a.w[ids, :, None] * a.coords[ids, None, :])
        v = (
            np.einsum("bq,nbpq->np", h, (w[:, a.ids] @ a.inv)[:, :, :3])
            * scale
            / ids.sum()
        )
        insert(v, 1.72)
    for side in ("Left", "Right"):
        thigh = point(side + "UpLeg")
        knee = point(side + "Leg")
        foot = point(side + "Foot")
        toe = point(side + "ToeBase")
        insert(knee, 3.38)
        insert(0.5 * (thigh + knee), 3.88)
        insert(0.5 * (knee + foot), 2.95)
        insert(foot, 2.4)
        insert(toe, 2.2)
    return np.stack(result, axis=1), np.array(sizes)


def sweep(spans, frames):
    """Pass above the blade at the common midpoint of the right swings."""
    goal = np.zeros((len(frames), 3))
    for name in ("StrikingRoundRightSword", "StrikingSemiroundRightSword"):
        sl = spans[name]
        t = frames[sl]
        for k, (mag, mean, width) in enumerate(
            [(-2.6, 6.47, 0.29), (6.35, 6.21, 0.19), (6.38, 6.47, 0.222)]
        ):
            goal[sl, k] = mag * np.exp(-(((t - mean) / width) ** 2))
    return goal


def blend_matrix(rotations, start, end, times):
    """Interpolate rotations on their shortest arc using Rodrigues' formula."""
    r0 = rotations[start]
    r1 = rotations[end]
    rel = r0.transpose(-1, -2) @ r1
    skew = 0.5 * (rel - rel.transpose(-1, -2))
    sine = torch.sqrt((0.5 * skew.square().sum((-1, -2))).clamp(min=1.0e-12))
    cosine = 0.5 * (torch.diagonal(rel, dim1=-1, dim2=-2).sum(-1) - 1.0)
    angle = torch.atan2(sine, cosine)
    theta = angle[:, None] * times[None]
    u = torch.sin(theta) / sine[:, None]
    v = (1 - torch.cos(theta)) / sine[:, None].square()
    return r0[:, None] @ (
        torch.eye(3)
        + u[:, :, None, None] * skew[:, None]
        + v[:, :, None, None] * (skew @ skew)[:, None]
    )


def prepare(m):
    """Identify nearby keys and sample the blade, crossguard and sheath."""
    a = m.actor
    J, R, T = m.joints, m.board, m.center
    S, P, U, C = m.blade, m.hilt, m.sheath, m.socket
    mask, links = m.held, m.links
    shoulders = np.array(
        [a.names["Left" + k] for k in ("Shoulder", "Arm", "ForeArm", "Hand", "Grasp")]
    )
    body = np.array(
        [
            a.names[k]
            for k in (
                "RightArm",
                "RightForeArm",
                "RightHand",
                "RightGrasp",
                "Head",
                "Spine02",
                "Spine",
                "LeftUpLeg",
                "Hips",
            )
        ]
    )
    rel = J[:, shoulders]
    shield = R @ GRIP + T
    radii = np.array([3.45, 2.63, 2.14, 2.0, 4.18, 5.25, 4.25, 3.25, 4.35])
    Y = np.array(
        [
            -4,
            -3.15,
            -2,
            -1,
            0,
            1.25,
            2.5,
            4.0,
            5.5,
            7.5,
            9.5,
            11.5,
            13.5,
            15.5,
            17.5,
            19.5,
            21.5,
            23.5,
            25.0,
            26.0,
        ]
    )
    pts = np.vstack(
        (
            np.c_[Y * 0, Y, Y * 0],
            np.c_[np.linspace(-3.2, 3.2, 7), np.full(7, 3.55), np.zeros(7)],
        )
    )
    V = pts @ S.transpose(0, 2, 1) + P[:, None]
    r = np.r_[
        [0.95, 0.95, 0.8, 0.67, 0.67, 0.67, 0.67],
        np.full(len(Y) - 7, 0.85),
        np.full(7, 0.7),
    ]
    r[17:20] = [0.63, 0.52, 0.45]
    loaded = norm(S[:, :, 1]) > 0.8
    L = (V - T[:, None]) @ R
    hits = (board_dist(L) - r).min(1) < 0.45
    cloud, sizes = centers(m)
    cloud = np.concatenate([J[:, body], cloud], axis=1)
    radii = np.r_[radii, sizes]
    L = (cloud - T[:, None]) @ R
    near = (board_dist(L) - radii).min(1) < -0.35
    left = (rel[:, 1:4] - T[:, None]) @ R
    inside = (left[:, :, 2] > np.array([-2.2, -1.67, -0.76])).any(1)
    sheath = C[:, None] - np.linspace(0, 24, 17)[None, :, None] * U[:, None, :, 1]
    far = (board_dist((sheath - T[:, None]) @ R) < 1.43).any(1) & (
        norm(U[:, :, 1]) > 0.8
    )
    active = ((hits & loaded) | near | inside | far) & mask
    for _ in range(3):
        active[links[active[links].any(1)].ravel()] = True
    active &= mask
    return shoulders, body, rel, shield, radii, V, r, active, pts, cloud


def solve(m):
    """Solve both rigid attachments and the four left arm rotations jointly."""
    a, w, J = m.actor, m.w, m.joints
    R, T, S, P, U, C = m.board, m.center, m.blade, m.hilt, m.sheath, m.socket
    spans, links, mounted = m.spans, m.links, m.parked
    step, sheath, fluency, rounds = 2.60, 1.1, 1.35, 85
    shoulders, body, rel, shield, rad, V, r, active, pts, cloud = prepare(m)
    idx = np.flatnonzero(active)
    if not len(idx):
        raise ValueError("No active shield frames")
    f = torch.float64

    def fixed(v):
        return torch.as_tensor(np.asarray(v), dtype=f)

    def t(v):
        return fixed(v[idx])

    def sq(v):
        return v.square().sum()

    def tr(v):
        return v.transpose(-1, -2)

    def length(v):
        return torch.linalg.vector_norm(v, dim=-1)

    def move(Q, v):
        return (Q @ v[..., None]).squeeze(-1)

    def dist(v):
        return torch.nn.functional.relu(v)

    def surface(v, r):
        x, y, z = v.unbind(-1)
        u = abs(x)
        return torch.minimum(
            torch.minimum(z - 1.42 + r, 12.5 - y + r),
            torch.minimum(
                9.86 - u + r,
                torch.minimum(
                    8.99 + y * 0.582 - u * 0.813 + r, 9.51 + y * 0.343 - u * 0.94 + r
                ),
            ),
        )

    # Physical constraints in the actor's world frame.
    reach = t(np.diff(rel, axis=1))
    base = t(rel[:, 0])
    reference = t(rel[:, 1:])
    J0 = t(cloud)
    Jr = fixed(rad)
    path_goal = sweep(spans, m.frames)
    goal = t(path_goal)
    sweep_weight = t((norm(path_goal) > 0.05)[:, None])
    oldR = t(R)
    oldT = t(T)
    oldGrip = t(shield)
    handle = fixed(GRIP)
    rest = t(V - C[:, None])
    oldC = t(C)
    tip = t(-U[:, :, 1] * 24)
    fraction = fixed(np.linspace(0, 1, 17))
    scab_radius = fixed(np.linspace(1.44, 0.95, 17))
    scab_visible = t(norm(U[:, :, 1]) > 0.8)
    sword = fixed(r)
    loaded = t(norm(S[:, :, 1]) > 0.8)
    sword_moves = t(mounted.astype(float))
    arm = unit(rel[:, 2] - rel[:, 1])
    fore = unit(rel[:, 3] - rel[:, 2])
    bind = a.transforms()
    elbow, hand = shoulders[2:4]
    neutral = unit(
        w[:, hand, :3, :3]
        @ np.linalg.solve(bind[hand, :3, :3], bind[hand, :3, 3] - bind[elbow, :3, 3])
    )
    arm0 = t(arm)
    fore0 = t(fore)
    neutral0 = t(neutral)
    bend0 = dot(fore0, neutral0).clamp(max=0.34)
    right = J[:, body[2:4]]
    right = np.concatenate((right, np.mean(right, axis=1, keepdims=True)), axis=1)
    lref = np.concatenate(
        (rel[:, 3:], np.mean(rel[:, 3:], axis=1, keepdims=True)), axis=1
    )
    near = t(right)
    radius = length(t(lref[:, :, None] - right[:, None])).clamp(max=4.67) - 0.02
    floor = fixed([-2.14, -1.63, -0.69])
    # Permit more angular travel in the fastest part of a slash.
    link = links[active[links].any(1)]
    i, j = link.T
    lookup = np.full(len(w), len(idx))
    lookup[idx] = np.arange(len(idx))
    speed = norm(shield[i] - shield[j]) + norm(R[i, :, 2] - R[j, :, 2]) * 8
    factor = fixed(np.clip(speed / 7, 0.18, 1.0)[:, None])
    i, j = lookup[i], lookup[j]

    def path(v):
        x = torch.cat([v, torch.zeros_like(v[:1])])
        return x[i] - x[j]

    def solve_pose(x):
        delta = x.reshape(-1, 7, 3)
        q = rotations(delta[:, :5] / 7.5)
        pose = move(q[:, :4], reach).cumsum(1) + base[:, None]
        grip = oldGrip + pose[:, 3] - reference[:, 3]
        R2 = q[:, 4] @ oldR
        T2 = grip - R2 @ handle
        # The sword and scabbard stay together, even though their axes are opposite.
        D = rotations(delta[:, 6:] * sword_moves[:, None, None] / 16).squeeze(1)
        C2 = oldC + delta[:, 5] * sword_moves[:, None]
        position = rest @ tr(D) + C2[:, None]
        return delta, q, pose, R2, T2, D, C2, position

    def intermediate(params, which):
        _, _, _, R2, T2, D, C2, _ = params
        lo, hi = which

        def blend(v):
            return v[lo, None] + (v[hi] - v[lo])[:, None] * moment[None, :, None]

        axes = blend_matrix(R2, lo, hi, moment)
        origin = blend(T2)
        blade_axes = blend_matrix(D @ rotS, lo, hi, moment)
        blade_origin = blend(move(D, relS) + C2)
        blade = (
            (baseS * blend(scaS)[:, :, None]) @ tr(blade_axes)
            + (blade_origin - origin)[:, :, None]
        ) @ axes
        case_axes = blend_matrix(D @ rotU, lo, hi, moment)
        case = (
            (blend(C2) - origin)[:, :, None]
            - (case_axes[:, :, :, 1] * 24 * blend(scaU)[:, :, 1:2])[:, :, None]
            * fraction[None, None, :, None]
        ) @ axes
        return surface(blade, sword + 0.24), surface(case, scab_radius)

    # All three props are visible over these continuous playback intervals.
    keep = (
        active[link].all(1)
        & (norm(S[link, :3, 1]) > 0.8).all(1)
        & (norm(U[link, :3, 1]) > 0.8).all(1)
    )
    keep &= link[:, 1] == link[:, 0] + 1
    for sl in spans.values():
        keep &= link[:, 1] != sl.start
    all_pairs = lookup[link[keep]].T
    moment = fixed([0.12, 0.25, 0.38, 0.5, 0.62, 0.75, 0.88])
    scaS = t(np.linalg.norm(S, axis=1))
    scaU = t(np.linalg.norm(U, axis=1))
    rotS = t(S) / scaS[:, None].clamp(min=0.1)
    rotU = t(U) / scaU[:, None].clamp(min=0.1)
    baseS = fixed(pts)
    relS = t(P - C)
    risky = None

    def loss(x, penalty):
        value = torch.tensor(x, dtype=f, requires_grad=True)
        delta, q, pose, R2, T2, D, C2, position = solve_pose(value)
        p = pose - reference
        qtip = move(D, tip) - tip + C2 - oldC
        shift = C2 - oldC
        axis = R2 - oldR
        dc = T2 - oldT
        cost = (
            sq(p[:, 0]) * 2
            + sq(p[:, 1]) * 0.35
            + sq(p[:, 2]) * 0.23
            + sq(p[:, 3]) * 0.20
        )
        cost += (
            sq(delta[:, :1]) * 0.28
            + sq(delta[:, 1:3]) * 0.055
            + sq(delta[:, 3]) * 0.035
            + sq(delta[:, 4]) * 0.032
        )
        cost += step * (
            sq(dc) * 1.7
            + sq(axis[:, :, 0]) * 63
            + sq(axis[:, :, 1]) * 102
            + sq(axis[:, :, 2]) * 18
        )
        cost += sheath * (
            sq(qtip) * 1.1
            + sq(shift) * 0.44
            + sq(shift[:, 1]) * 0.33
            + sq(delta[:, 6]) * 0.09
            + sq(delta[:, 5:]) * 0.005
        )
        held = move(q[:, 3], oldR[:, :, 1])
        cost += (
            0.14 * sq(delta[:, 3] - delta[:, 4])
            + 125 * sq(held - R2[:, :, 1])
            + 2600 * sq(dist(length(held - R2[:, :, 1]) - 0.165))
        )
        cost += 3.5 * sq(delta[:, 3] - delta[:, 2]) + 350 * sq(
            dist(length(delta[:, 3] - delta[:, 2]) - 0.39)
        )
        cost += 240 * sq(
            dist(bend0 - 0.054 - dot(move(q[:, 2], fore0), move(q[:, 3], neutral0)))
        )
        cost += 90 * sq(dist(-0.78 - dot(move(q[:, 2], fore0), move(q[:, 1], arm0))))
        cost += 50 * sq(dist(length(delta[:, :5]) - 4.3))
        cost += (
            40 * sq(dist(length(p[:, 3]) - 4.75))
            + 27 * sq(dist(length(shift) - 4.5))
            + 8 * sq(dist(length(qtip) - 3.4))
        )
        cost += 18 * sq((dc - goal) * sweep_weight)
        # Keep the hands apart, including the centers of the palms.
        lnew = torch.cat([pose[:, 2:], pose[:, 2:].mean(1, keepdim=True)], 1)
        cost += 480 * sq(dist(radius - length(lnew[:, :, None] - near[:, None])))
        # Body collisions with the board
        inside = surface((J0 - T2[:, None]) @ R2, Jr)
        left = ((pose[:, :3] - T2[:, None]) @ R2)[:, :, 2] - floor
        cost += min(penalty, 450) * (0.54 * sq(dist(inside)) + 1.16 * sq(dist(left)))
        # Blade and hilt collision with the board
        L = (position - T2[:, None]) @ R2
        distance = surface(L, sword + 0.31)
        sheath_path = C2[:, None] + move(D, tip)[:, None] * fraction[None, :, None]
        scab_dist = surface((sheath_path - T2[:, None]) @ R2, scab_radius)
        cost += penalty * (
            0.21 * sq(scab_visible[:, None] * dist(scab_dist))
            + 0.51 * sq(scab_visible * dist(scab_dist.amax(1)))
        )
        cost += penalty * (
            0.32 * sq(loaded[:, None] * dist(distance))
            + 0.68 * sq(loaded * dist(distance.amax(1)))
        )
        # Clearance to shield arm, where the scabbard is attached
        closest = position[:, [0, 2, 4, 6, 7, 9, 13, 16, 19, 20, 23, 26]]
        left_side = torch.cat(
            [
                pose[:, :4],
                pose[:, 2:].mean(1, keepdim=True),
                (pose[:, 1:3].mean(1, keepdim=True)),
            ],
            dim=1,
        )
        Lgap = length(closest[:, :, None] - left_side[:, None])
        cost += (
            min(penalty, 270)
            * 0.22
            * sq(
                sword_moves[:, None, None]
                * dist(fixed([3.65, 3.15, 2.65, 2.6, 2.54, 2.84]) - Lgap)
            )
        )
        # Keep the mouth of the scabbard at belt height and close to the hip.
        hips = J0[:, 8]
        cost += 4.0 * sq(dist(length(C2 - hips) - 8.65) * sword_moves)
        cost += 30.0 * sq(dist(6.7 - length(C2 - hips)) * sword_moves)
        cost += 7.0 * sq(dist(4.4 - length(C2 - J0[:, 7])) * sword_moves)
        cost += fluency * (
            2.5 * sq(path(delta.reshape(len(idx), -1)) / factor.sqrt())
            + 5.0 * sq(path(dc) / factor.sqrt())
            + 1.6 * sq(path(qtip) / factor.sqrt())
            + 3.1 * sq(path(shift) / factor.sqrt())
        )
        cost += fluency * 7 * sq(dist(length(path(dc)) - 1.0 - 1.4 * factor[:, 0]))

        if risky is not None and risky.shape[1]:
            bm, cm = intermediate((delta, q, pose, R2, T2, D, C2, position), risky)
            cost += penalty * (
                0.095 * sq(dist(bm.amax(-1)))
                + 0.084 * sq(dist(cm.amax(-1)))
                + 0.066 * sq(dist(bm))
                + 0.05 * sq(dist(cm))
            )
        cost.backward()
        return float(cost.detach()), value.grad.numpy()

    x = np.zeros(len(idx) * 21)
    for penalty in [3.0, 35.0, 290.0, 1650.0, 2500.0]:

        if penalty > 1000:
            state = solve_pose(fixed(x))
            bmid, cmid = intermediate(state, all_pairs)
            danger = (bmid.amax((1, 2)) > 0.005) | (cmid.amax((1, 2)) > 0.005)
            risky = all_pairs[:, danger.numpy()]

        res = minimize(
            loss,
            x,
            args=(penalty,),
            jac=True,
            method="L-BFGS-B",
            options={"maxiter": rounds, "maxcor": 12},
        )
        if res.status not in (0, 1) or not np.isfinite(res.fun):
            raise ValueError(f"Shield fit failed {res.message}")
        x = res.x
    final = solve_pose(fixed(x))
    B = np.tile(np.eye(3), (len(w), 5, 1, 1))
    Q = np.tile(np.eye(3), (len(w), 1, 1))
    Y = T.copy()
    Z = C.copy()
    B[idx], Y[idx], Q[idx], Z[idx] = [final[j].numpy() for j in (1, 4, 5, 6)]
    return B, Y, Q, Z


def patches(m, corrections):
    """Convert the world corrections to local tracks, preserving all other channels."""
    a, w, c = m.actor, m.w, m.socket
    arm, center, gear, socket = corrections
    hilt = np.einsum("eij,ej->ei", gear, m.hilt - c) + socket
    chain = [a.names["Left" + k] for k in ("Shoulder", "Arm", "ForeArm", "Hand")]
    rot = arm[:, :4] @ w[:, chain, :3, :3]
    parent = next(i for i, node in enumerate(a.nodes) if chain[0] in node.children)
    old = np.concatenate([w[:, parent, None, :3, :3], rot[:, :-1]], axis=1)
    local = np.linalg.solve(old, rot)
    for clip in a.a.animations:
        sl = m.spans[clip.name]
        tracks = tracks_for(a, clip)
        rows = {}
        if (
            np.max(abs(arm[sl] - np.eye(3))) > 1.0e-7
            or np.max(abs(c[sl] - socket[sl])) > 1.0e-7
        ):
            for bone, q, pos in (
                ("Shield", arm[:, 4], center),
                ("Sword", gear, hilt),
                ("Scabbard", gear, socket),
            ):
                if bone != "Shield" and not m.parked[sl].any():
                    continue
                base = tracks[bone, "rotation"][:-1]
                rows[bone, "rotation"] = (
                    Rotation.from_matrix(q[sl]) * Rotation.from_quat(base)
                ).as_quat()
                rows[bone, "translation"] = pos[sl] / m.scale
                if bone != "Shield":
                    # Preserve the held sword and stationary scabbard transforms.
                    for path in ("rotation", "translation"):
                        keep = ~m.parked[sl]
                        rows[bone, path][keep] = tracks[bone, path][:-1][keep]
            for index, node in enumerate(chain):
                rows[a.nodes[node].name, "rotation"] = Rotation.from_matrix(
                    local[sl, index]
                ).as_quat()
        edits = {
            (name, path): validate(
                np.vstack([v, v[0]]), path, len(v), clip.extras["loop"]
            )
            for (name, path), v in rows.items()
        }
        yield clip, tracks, edits


def collision_test(m, name):
    """Check triangles on the actual blade or scabbard against the shield face."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, numpy_to_vtkIdTypeArray
    from vtkmodules.vtkCommonCore import vtkPoints
    from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
    from vtkmodules.vtkCommonMath import vtkMatrix4x4
    from vtkmodules.vtkFiltersModeling import vtkCollisionDetectionFilter

    a = m.actor

    def shape(key):
        mesh = a.a.meshes[a.nodes[a.names[key]].mesh]
        prim = mesh.primitives[0]
        v = a.get(prim.attributes.POSITION) * m.scale
        tri = a.get(prim.indices).reshape(-1, 3)
        pts = vtkPoints()
        pts.SetData(numpy_to_vtk(v.astype(float), deep=True))
        cells = vtkCellArray()
        cells.SetData(
            3,
            numpy_to_vtkIdTypeArray(
                np.ascontiguousarray(tri.ravel(), dtype=np.int64), deep=True
            ),
        )
        part = vtkPolyData()
        part.SetPoints(pts)
        part.SetPolys(cells)
        return part

    detector = vtkCollisionDetectionFilter()
    mat = vtkMatrix4x4()
    detector.SetInputData(0, shape("Shield"))
    detector.SetInputData(1, shape(name))
    detector.SetMatrix(0, vtkMatrix4x4())
    detector.SetMatrix(1, mat)
    detector.SetBoxTolerance(0)
    detector.SetCellTolerance(0)
    detector.SetCollisionModeToFirstContact()
    detector.GenerateScalarsOff()

    def check(relative):
        mat.DeepCopy(relative.ravel())
        detector.Update()
        return detector.GetNumberOfContacts() > 0

    return check


def build(src, dst, samples=10):
    if src.name != "Soldier A.glb" or samples < 1:
        raise ValueError("Expected Soldier A.glb and a positive sample count")
    if src.resolve() == dst.resolve() or (dst.exists() and dst.samefile(src)):
        raise ValueError("Use a separate output file")
    a, doc = subset(src, ("",))
    if (
        len(a.v) != 34027
        or len(a.ids) != 34
        or (a.a.asset.extras or {}).get("playbackSubdivisions") != 12
    ):
        raise ValueError("Expected the restored Soldier A playback GLB")
    m = Motion(a)
    tests = {name: collision_test(m, name) for name in ("Sword", "Scabbard")}
    corrections = solve(m)
    binary = bytearray(a.data)
    hands = HandSurfaces(a)
    count = 0
    hits = {name: [] for name in tests}
    for (clip, tracks, edits), record in zip(
        patches(m, corrections), doc["animations"], strict=True
    ):
        tracks.update(edits)
        dense = sample_tracks(a, clip, tracks, samples)
        world = world_matrices(a, dense)[:-1]
        for k, num in hands.intersections(world, m.scale):
            raise ValueError(f"{clip.name} key {k/samples}: {num} hand intersections")
        shield = world[:, a.names["Shield"]]
        active = np.repeat(m.held[m.spans[clip.name]], samples) & (
            norm(shield[:, :3, 1]) > 0.9
        )
        count += int(active.sum())
        for name, test in tests.items():
            obj = world[:, a.names[name]]
            use = active & (norm(obj[:, :3, 1]) > 0.1)
            relative = np.linalg.solve(shield[use], obj[use])
            relative[:, :3, 3] *= m.scale
            for k, transform in zip(np.flatnonzero(use), relative, strict=True):
                if test(transform):
                    hits[name].append((clip.name, k / samples))
        for (bone, path), values in edits.items():
            append_track(doc, binary, record, (a.names[bone], path), values)
    for name, bad in hits.items():
        if bad:
            raise ValueError(
                f"{name} crossed the shield in {len(bad)} samples including {bad[:4]}"
            )
    dst.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp) / src.name
        save(staged, doc, binary)
        export(staged, dst)
    return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src", type=Path)
    parser.add_argument("dst", type=Path)
    parser.add_argument("--samples", type=int, default=10)
    torch.set_num_threads(1)
    print("Checked", build(**vars(parser.parse_args())), "shield poses")

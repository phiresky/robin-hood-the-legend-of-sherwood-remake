"""Articulate Marian's existing hand and cuff vertices without changing the bind shape."""

from types import SimpleNamespace
from typing import NamedTuple

import numpy as np
from marian_cloak_mesh import check_closed, unit
from restore_body import compile_views
from scipy import sparse
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial.transform import Rotation

# Tip positions on the unscaled bow in its own local frame, in metres.
BOW_LIMB = 0.5712
BOW_BRACE = -0.2184


class Calibration(NamedTuple):
    # Local positions in millimetres. Revolute finger joints use degrees,
    # and each thumb joint has a full rotation vector in radians.
    center: list
    bend: list
    depth: list
    offset: list
    thumb: tuple


# Solve each side independently. The ungloved fingers need to clear the
# 10 mm radius bow grip on the left and the 12.5 mm sword grip on the right.
CHARTS = {
    "Left": Calibration(
        [18.07432, -85.87025],
        [66.66116, 51.21077, 47.69524],
        [93.77531, 123.31991, 149.47108],
        [-5.67951, -6.56774, 0.03539],
        ([0.02515, 0.13174, 0.25875], [1.09095, 0.55176, 0.10929]),
    ),
    "Right": Calibration(
        [20.84672, -86.12875],
        [59.13983, 53.1889, 47.79894],
        [95.44769, 125.47422, 148.75359],
        [-4.82899, -6.45161, 0.13837],
        ([-0.04949, 0.21074, 0.3017], [0.88644, 0.49333, 0.17953]),
    ),
}


class Bridge(NamedTuple):
    sleeve: list
    forearm: int
    elbow: np.ndarray
    cuff: np.ndarray
    bind: np.ndarray


class Hand(NamedTuple):
    grip: int
    bends: list
    wrist: int
    frame: np.ndarray
    orientation: np.ndarray
    chart: Calibration
    bridge: Bridge


def parts(a, s):
    """Find the thumb by surface distance, then project into the knuckle frame."""
    b = a.transforms()
    h = a.names[s + "Hand"]
    ids = np.where((a.w * (a.j == a.ids.index(h))).sum(1) > 0.16)[0]
    V = (a.v[ids] - b[h, :3, 3]) * 1000
    T = a.faces[np.isin(a.faces, ids).all(1)]
    U, iv = np.unique(V, axis=0, return_inverse=True)
    F = iv.ravel()[np.searchsorted(ids, T)]
    edges = np.column_stack([F.ravel(), np.roll(F, 1, 1).ravel()])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    lengths = np.linalg.norm(U[edges[:, 0]] - U[edges[:, 1]], axis=1)
    G = sparse.coo_matrix((lengths, edges.T), shape=(len(U),) * 2).tocsr()

    def groups(depth, minimum, count):
        below = np.flatnonzero(U[:, 1] < -depth)
        n, C = connected_components(G[below][:, below], directed=False)
        patches = [below[C == j] for j in range(n) if (C == j).sum() > minimum]
        if len(patches) != count:
            raise ValueError(f"{s} hand has unexpected topology at {depth} mm")
        return sorted(patches, key=lambda q: U[q, 2].mean())

    fingers, thumb = groups(96, 10, 2)
    td = dijkstra(G, directed=False, indices=thumb, min_only=True)
    fd = dijkstra(G, directed=False, indices=fingers, min_only=True)
    if not np.isfinite(fd + td).all():
        raise ValueError(f"Disconnected vertices on {s} hand")
    frac = np.clip(0.5 + (fd - td) / 26, 0, 1) * np.clip((-U[:, 1] - 22) / 45, 0, 1)
    centers = np.array([U[q].mean(0) for q in groups(130, 8, 4)])
    index = centers[-1]
    pinky = centers[0]
    axis = unit(index - pinky)
    vx = unit(np.cross(-unit(centers.mean(0)), axis))
    vy = unit(np.cross(axis, vx))
    Q = np.column_stack([vx, vy, axis])
    if s == "Left":
        Q[:, 0] *= -1
    return U @ Q, ids, iv.ravel(), frac, Q


def fingers(v, thumb, chart):
    _, y, z = v.T
    h = -y
    # Shorten the pinky to its natural knuckle.
    row = chart.depth
    spans = [34.0, 26.0, 24.0]
    pinky = np.clip((30 - z) / 22.0, 0.0, 1.0)
    curl = np.clip(
        (h[:, None] + pinky[:, None] * [3.0, 5.0, 8.0] - row) / spans + 0.5, 0, 1
    ) * (1 - thumb[:, None])
    opposition = (
        np.clip((h[:, None] - [54.0, 83.0]) / [22.0, 25.0] + 0.5, 0, 1) * thumb[:, None]
    )
    return np.column_stack(
        [
            1 - curl[:, 0] - opposition[:, 0],
            -np.diff(curl, axis=1),
            curl[:, 2],
            opposition[:, 0] - opposition[:, 1],
            opposition[:, 1],
        ]
    )


def split_weight(J, W, ids, index, links, mix):
    """Redistribute only the selected influence, retaining four slots per vertex."""
    sel = J[ids] == index
    total = (sel * W[ids]).sum(1)
    w = np.column_stack([np.where(sel, 0, W[ids]), mix * total[:, None]])
    j = np.column_stack([J[ids], np.tile(links, (len(ids), 1))])
    top = np.argsort(-w, axis=1, kind="stable")[:, :4]
    value = np.take_along_axis(w, top, axis=1)
    value[value < 1.0e-6] = 0
    W[ids] = value / value.sum(1, keepdims=True)
    J[ids] = np.where(value > 0, np.take_along_axis(j, top, axis=1), 0)


def rig(a, d):
    b = a.transforms()
    skin = d["skins"][0]
    inv = list(a.get(skin["inverseBindMatrices"]))
    attr = d["meshes"][0]["primitives"][0]["attributes"]
    J = a.get(attr["JOINTS_0"]).copy()
    W = a.get(attr["WEIGHTS_0"]).copy()

    def joint(parent, name, local, offset):
        idx = len(d["nodes"])
        d["nodes"].append({"name": name, "translation": local.tolist()})
        d["nodes"][parent].setdefault("children", []).append(idx)
        skin["joints"].append(idx)
        inv.append(np.linalg.inv(offset).T.reshape(-1))
        return idx, len(inv) - 1

    rigs = {}
    for side in ("Left", "Right"):
        q, ids, iv, t, Q = parts(a, side)
        chart = CHARTS[side]
        h = a.names[side + "Hand"]
        full = b[h, :3, :3]
        p = b[h, :3, 3]
        P = full / np.linalg.norm(full, axis=0)

        # Distribute wrist twists up the sleeve. The original hand still
        # records the source gesture and remains available to other tools.
        joint_fore = a.names[side + "ForeArm"]
        curve = b[joint_fore]
        sleeve = []
        fractions = np.array([0.0, 0.26, 0.50, 0.73, 0.89, 1.0])
        parent = joint_fore
        for k, r in enumerate(fractions[1:]):
            sleeve.append(
                (*joint(parent, side + "Cuff" + str(k), np.zeros(3), curve), r)
            )
            parent = sleeve[-1][0]
        origin, link = joint(parent, side + "Grip", np.zeros(3), b[h])
        for key in ("rotation", "translation", "scale"):
            if key in d["nodes"][h]:
                d["nodes"][origin][key] = d["nodes"][h][key]

        links = [link]
        bends = []
        for i in range(5):
            if i in (0, 3):
                parent, prev = origin, np.zeros(3)
            if i < 3:
                point = [chart.offset[i], -chart.depth[i], 42.0]
                rot = [0, 0, np.deg2rad(chart.bend[i])]
            elif i == 3:
                point, rot = [23.0, -54.0, 55.0], chart.thumb[0]
            else:
                point, rot = [26.0, -83.0, 74.0], chart.thumb[1]
            off = Q @ point * 0.001
            offset = b[h].copy()
            offset[:3, 3] += off
            n, j = joint(
                parent,
                side + ("Knuckle", "Finger", "Tip", "Thumb", "ThumbTip")[i],
                np.linalg.solve(full, off - prev),
                offset,
            )
            axis = np.linalg.det(Q) * P.T @ Q @ rot
            links.append(j)
            bends.append((n, axis))
            parent, prev = n, off
        mix = fingers(q, t, chart)[iv]
        split_weight(J, W, ids, a.ids.index(h), links, mix)
        J[J == a.ids.index(h)] = link
        elbow = curve[:3, 3]
        cuff = p + Q @ np.array([0.008, -0.030, 0.010])
        axis = cuff - elbow
        rows = np.flatnonzero((J == a.ids.index(joint_fore)).any(1))
        phase = np.clip((a.v[rows] - elbow) @ axis / (axis @ axis), 0, 1)
        mix = np.column_stack(
            [np.interp(phase, fractions, v) for v in np.eye(len(fractions))]
        )
        links = [a.ids.index(joint_fore), *(k for n, k, amt in sleeve)]
        split_weight(J, W, rows, a.ids.index(joint_fore), links, mix)
        bridge = Bridge(sleeve, joint_fore, curve, cuff, b[h])
        rigs[side] = Hand(origin, bends, h, Q, P, chart, bridge)
    check_closed({"POSITION": a.v, "JOINTS_0": J, "WEIGHTS_0": W}, a.faces)
    edits = {}
    for i, buf in [
        (attr["JOINTS_0"], J),
        (attr["WEIGHTS_0"], W),
        (skin["inverseBindMatrices"], np.array(inv, dtype="<f4")),
    ]:
        ac = d["accessors"][i]
        ac["count"] = len(buf)
        edits[ac["bufferView"]] = buf.tobytes()
    return rigs, compile_views(SimpleNamespace(doc=d, view=a.view), edits)


def basis(d, z):
    y = unit(np.cross(z, d))
    return np.column_stack([np.cross(y, z), y, z])


def pose(m, rig, side, grip, axis, arrow=False):
    """Set the grip line along the handle and allow only bounded axial slide."""
    h, Q, P, chart = rig.wrist, rig.frame, rig.orientation, rig.chart
    hand = m[h]
    wrist = hand[:3, 3]
    fore = unit(wrist - m[rig.bridge.forearm, :3, 3])
    z = unit(axis)
    offset = grip - wrist
    reach = grip - m[rig.bridge.forearm, :3, 3]
    desired = 0.49 * offset + 0.051 * fore + 0.047 * unit(reach)
    center = Q @ np.r_[chart.center, 45.0] * 0.001
    if arrow:
        center = Q @ np.array([0.025, -0.087, 0.052])
    source = basis(center, Q[:, 2])
    if np.linalg.norm(np.cross(z, desired)) < 0.008:
        desired = fore
    frame = basis(desired, z)
    R = frame @ source.T
    t = np.clip(z @ (R @ center - offset), -0.017, 0.017)
    if side == "Left":
        t = np.clip(z @ (R @ center - offset), -0.045, 0.028)
    if arrow:
        t = 0
    target = grip + t * z
    delta = target - wrist - R @ center
    H = hand[:3, :3]
    H0 = H / np.linalg.norm(H, axis=0)
    local_r = H0.T @ R @ P
    local_t = np.linalg.solve(H, delta)
    return local_t, Rotation.from_matrix(local_r).as_rotvec(), 0.84 if arrow else 1.0


def parallel(a, b):
    v = np.cross(a, b)
    if np.linalg.norm(v) < 1.0e-8 and a @ b < 0:
        v = np.cross(a, np.eye(3)[np.argmin(np.abs(a))])
        return Rotation.from_rotvec(unit(v) * np.pi)
    return Rotation.from_rotvec(unit(v) * np.arctan2(np.linalg.norm(v), a @ b))


def cuff_pose(W, limb, aux, rotation, shift):
    """Interpolate forearm roll over its full length and bend near the wrist."""
    sleeve, joint, rest, cuff, b = aux
    R = Rotation.from_rotvec(rotation).as_matrix()
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = shift
    hand = W[limb] @ T @ np.linalg.inv(b)
    aim = Rotation.from_matrix(hand[:3, :3])
    target = (hand @ np.r_[cuff, 1])[:3]
    arm = W[joint] @ np.linalg.inv(rest)
    elbow = W[joint, :3, 3]
    elbow0 = rest[:3, 3]
    axis = unit(cuff - elbow0)
    direction = unit(target - elbow)
    prior = Rotation.from_matrix(arm[:3, :3])
    proximal = parallel(prior.apply(axis), direction) * prior
    distal = parallel(aim.apply(axis), direction) * aim
    twist = distal * proximal.inv()
    wrist = aim * distal.inv()
    actual_parent = W[joint]
    for node, _, r in sleeve:
        basis = Rotation.from_rotvec(twist.as_rotvec() * r) * proximal
        bend = np.clip((r - 0.5) / 0.5, 0, 1)
        basis = Rotation.from_rotvec(wrist.as_rotvec() * bend) * basis
        p = elbow + r * (target - elbow)
        p0 = elbow0 + r * (cuff - elbow0)
        g = np.eye(4)
        g[:3, :3] = basis.as_matrix()
        g[:3, 3] = p - basis.apply(p0)
        world = g @ rest
        local = np.linalg.solve(actual_parent, world)
        actual_parent = world
        yield node, Rotation.from_matrix(local[:3, :3]).as_rotvec(), local[:3, 3]

"""Fit Tuck's stowed mace to the front of his robe and clear the moving sleeves.

All distances are in native sprite pixels. Separate the head and four pieces
of the shaft from the animated surface with supporting planes. The translation
correction is shared by adjacent keys so contact between keys is considered.
"""

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import coo_matrix
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

from repair_cast import tracks_for
from soldier_restore_arms import unit
from stock_playback import sample_tracks, world_matrices
from tuck_restore_clearance import planes
from tuck_restore_posture import px

HEAD = 8.85
LENGTH = 12.14


def frame(a, w):
    """Keep the shaft hanging under gravity until a fall rolls the hips onto the floor."""
    p = px(a)
    i = a.names["Hips"]
    hip = w[:, i, :3, 3] * p
    Q = w[:, i, :3, :3] @ np.linalg.inv(a.transforms()[i, :3, :3])
    pitch = np.degrees(np.arctan2(-Q[:, 1, 2], Q[:, 1, 1]))
    amount = np.clip((85 - pitch) / 15, 0, 1) * np.clip((pitch + 60) / 45, 0.0, 1)
    Q = (
        Q
        @ Rotation.from_euler(
            "x", (-amount * pitch).reshape(-1, 1), degrees=True
        ).as_matrix()
    )
    return hip, Q


def shaft(down, basis):
    """Orient the rigid prop with its decorated side outwards."""
    axis = unit(-(basis @ down[..., None])[..., 0])
    front = unit(np.cross(basis[..., 0], axis))
    return np.stack([np.cross(axis, front), axis, front], -1)


def weights(a):
    rows = np.repeat(np.arange(len(a.v)), a.w.shape[1] * 4)
    cols = a.j.astype(int)[:, :, None] * 4 + np.arange(4)
    data = a.w[:, :, None] * a.coords[:, None]
    return coo_matrix(
        (data.ravel(), (rows, cols.ravel())), shape=(len(a.v), len(a.ids) * 4)
    ).tocsr()


def supports(mace, v, hand, head, axis, front, dirs, pad=0.046):
    """Get the local separating plane for each nearby garment or arm section."""
    proj = dirs @ front
    points = v - head
    dots = points @ axis
    ok = (
        (dots > -16.8)
        & (dots < 5.7)
        & (np.einsum("ij,ij->i", points, points) - dots * dots < 13)
    )
    pv = points[ok]
    arm = hand[ok]
    h = dots[ok]
    for k in range(5):
        if k == 0:
            s, t = -2.3, 1.9
        else:
            s = -LENGTH + (k - 1) * 2.65
            t = s + 2.65
        near = (h > s - 1.6) & (h < t + 1.6)
        for limb in (False, True):
            this = near & (arm == limb)
            if not np.any(this):
                continue
            u = pv[this]
            if k:
                dist = np.sum((u - h[this, None] * axis) ** 2, axis=1)
                if dist.min() > 5:
                    continue
                u = u[dist < 7.3]
            # Push towards the outside of the robe. An approaching hand may
            # clear either side of the shaft.
            use = dirs if limb else dirs[proj > 0.22]
            bound = (u @ use.T).max(0)
            if k:
                co = use @ axis
                target = np.minimum(s * co, t * co) - 0.577 * np.sqrt(
                    np.maximum(0, 1 - co**2)
                )
            else:
                target = (mace @ use.T).min(0)
            gap = target - bound
            if gap.max() > 1.1:
                continue
            j = (
                gap.argmax()
                if limb
                else ((gap - pad) / np.maximum(0.3, use @ front)).argmax()
            )
            yield (*use[j], pad - gap[j])


def constraints(a, spans, active, G, Rb, body, skin, rate, floor):
    p = px(a)
    dirs = planes(118)
    limbs = ~body
    mesh = a.nodes[a.names["Mace"]].mesh
    prim = a.a.meshes[mesh].primitives[0]
    base = a.get(prim.attributes.POSITION) * p
    mh = base[base[:, 1] > 6.8] - [0, HEAD, 0]
    mh = mh[ConvexHull(mh).vertices]
    rows = []
    for c in a.a.animations:
        sl = spans[c.name]
        if not active[sl].any():
            continue
        X = world_matrices(a, sample_tracks(a, c, tracks_for(a, c), rate))[:-1]
        _, Q = frame(a, X)
        k = np.arange(len(X))
        first = k // rate + sl.start
        last = first + 1
        last[last == sl.stop] = sl.start if c.extras["loop"] else sl.stop - 1
        t = k / rate - k // rate
        C = G[first] * (1 - t[:, None]) + G[last] * t[:, None]
        rot = Rotation.from_matrix(Rb[first])
        diff = (rot.inv() * Rotation.from_matrix(Rb[last])).as_rotvec()
        Rmat = (rot * Rotation.from_rotvec(t[:, None] * diff)).as_matrix()
        for start in range(0, len(X), 36):
            m = (X[start : start + 36, a.ids] @ a.inv)[:, :, :3]
            verts = (
                skin @ m.transpose(1, 3, 0, 2).reshape(len(a.ids) * 4, -1)
            ).reshape(len(a.v), -1, 3).transpose(1, 0, 2) * p
            for j, pt in enumerate(verts):
                i = start + j
                if not active[first[i]]:
                    continue
                head = C[i] + Rmat[i, :, 1] * HEAD
                blocks = supports(
                    mh @ Rmat[i].T, pt, limbs, head, Rmat[i, :, 1], Q[i, :, 2], dirs
                )
                for q in blocks:
                    rows.append([first[i], last[i], t[i], *q])
    if floor:
        for name, sl in spans.items():
            if "Ladder" in name:
                continue
            for k in np.flatnonzero(active[sl]) + sl.start:
                y = G[k, 1] - (LENGTH - HEAD) * Rb[k, 1, 1]
                radius = 0.57 * np.sqrt(np.maximum(0, 1 - Rb[k, 1, 1] ** 2))
                if y < radius + 0.7:
                    rows.append([k, k, 0, 0.0, 1.0, 0.0, radius + 0.12 - y])
    return np.array(rows)


def project(rows, spans, active, smooth):
    """Resolve contact at a fractional frame by translating its endpoint keys."""
    if len(rows) == 0:
        return np.zeros((len(active), 3))
    i, j = rows[:, :2].astype(int).T
    t = rows[:, 2, None]
    u = rows[:, 3:6]
    b = rows[:, 6]
    links = np.array(
        [
            (k, k + 1)
            for sl in spans.values()
            for k in range(sl.start, sl.stop - 1)
            if active[k] and active[k + 1]
        ],
        int,
    )
    left, right = links.reshape(-1, 2).T

    def sq(v):
        return (v * v).sum()

    def loss(z):
        d = z.reshape(len(active), 3)
        delta = (1 - t) * d[i] + t * d[j]
        gap = np.maximum(0, b - (delta * u).sum(1))
        weight = 260
        resid = d[right] - d[left]
        cost = sq(d) + weight * sq(gap) + smooth * sq(resid)
        grad = 2 * d.copy()
        q = -2 * weight * gap[:, None] * u
        np.add.at(grad, i, q * (1 - t))
        np.add.at(grad, j, q * t)
        np.add.at(grad, left, -2 * smooth * resid)
        np.add.at(grad, right, 2 * smooth * resid)
        return cost, grad.ravel()

    sol = minimize(
        loss,
        np.zeros(len(active) * 3),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 150, "maxcor": 25},
    )
    if not sol.success:
        raise ValueError(f"Stowed weapon fit failed: {sol.message}")
    return sol.x.reshape(-1, 3)

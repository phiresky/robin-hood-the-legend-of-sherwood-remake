"""Separate the moving layers of Marian's one-piece costume without deleting faces.

The exported body duplicates vertices on UV seams. Use welded indices for
connectivity, then duplicate the original attributes only along moving seams.
Coordinates are in metres, with Y up and Z toward the front of the gown.
The atlas swatches here are rectangles in a 900-unit copy of the UV square.
"""

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components, maximum_flow
from scipy.spatial import Delaunay

BODY, CAPE, BOOT, LINING, SLEEVE = range(5)


def paired_edges(faces, n):
    """Match each half-edge with exactly one oppositely wound partner."""
    # The input may be uint16. Products of output vertex indices require int64.
    rows = np.column_stack([faces.ravel(), np.roll(faces, -1, 1).ravel()]).astype(
        np.int64
    )
    keys = rows.min(1) * n + rows.max(1)
    if len(keys) % 2 or np.any(rows[:, 0] == rows[:, 1]):
        raise ValueError("Degenerate seam or open costume")
    indices = np.argsort(keys).reshape(-1, 2)
    edges = rows[indices[:, 0]]
    if np.any(np.diff(keys[indices[:, 0]]) == 0) or not np.array_equal(
        rows[indices[:, 1], ::-1], edges
    ):
        raise ValueError("Costume has an open seam, reversed panel or nonmanifold edge")
    return edges, indices.T // 3


def check_closed(attrs, faces):
    """UV splits must agree in position AND skinning through the whole clip."""
    welded = np.column_stack([attrs[k] for k in ("POSITION", "JOINTS_0", "WEIGHTS_0")])
    if not np.all(np.isfinite(welded)):
        raise ValueError("Invalid costume weights or coordinates")
    _, index = np.unique(welded, axis=0, return_inverse=True)
    paired_edges(index.ravel()[faces], len(welded))


def seam(a):
    """Find the crimson boundary with a minimum cut over adjacent triangles."""
    u, inv = np.unique(a.v, axis=0, return_inverse=True)
    inv = inv.ravel()
    uv = np.clip(a.uv * np.array(a.pic.size), 0, np.array(a.pic.size) - 1).astype(int)
    col = np.asarray(a.pic)[uv[:, 1], uv[:, 0], :3].astype(float)
    f = a.faces.copy()
    F = inv[f]
    v = u[F].astype(float)
    tri_center = v.mean(1)
    x, y, z = tri_center.T
    red, green, _ = col[f].mean(1).T
    outer = np.abs(x)
    r = np.clip((0.6 * red - green) / 26, -1, 1)
    base = np.minimum(
        1, np.maximum((-z - 0.04) / 0.033, (outer - 0.265 + 0.096 * y) / 0.06)
    )
    # Colour identifies illuminated velvet. The hem and underarms need a geometric prior.
    base = np.maximum(
        base,
        np.clip(-1 * (z - 0.083) / 0.08, -1, 1)
        * np.clip((outer - 0.206 + 0.080 * y) / 0.06, 0, 1),
    )
    bias = 0.35 * np.clip(base, -1, 1) + 0.65 * r
    bias = np.where(
        y < 0.32,
        np.where(
            outer < 0.2,
            (-z - 0.09) / 0.035,
            np.clip((outer - 0.24) / 0.04, -0.6, 0.6)
            + 0.35 * r
            + np.clip((0.03 - z) / 0.08, -0.5, 0.5),
        ),
        bias,
    )
    bias = np.where(y > 0.80, np.minimum(bias, (0.094 - z) / 0.055 + 0.4 * r), bias)
    bias = np.where(
        (y > 1.10) & (outer > 0.125),
        0.95 * r + 0.05 * np.clip((0.026 - z) / 0.02, -1, 1),
        bias,
    )
    bias = np.minimum(np.clip(bias, -1, 1), np.clip((1.305 - y) / 0.019, -1, 1))
    area = np.linalg.norm(np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 1]), axis=1) * 0.5
    edges, (s, t) = paired_edges(F, len(u))
    delta = np.linalg.norm(u[edges[:, 1]] - u[edges[:, 0]], axis=1)
    # Costs are proportional to area or shared edge length. Prefer a cut across
    # a colour discontinuity over a shortcut through a pleat.
    n = len(F)
    cost = np.rint(
        1e7 * delta * 0.010 * np.clip(1 - 0.8 * abs(r[s] - r[t]), 0.12, 1)
    ).astype(int)
    sw = np.rint(1e7 * area * np.clip(bias, -1, 1)).astype(int)
    graph = sparse.coo_matrix(
        (
            np.r_[cost, cost, sw.clip(0), (-sw).clip(0)],
            (
                np.r_[s, t, np.full(n, n), np.arange(n)],
                np.r_[t, s, np.arange(n), np.full(n, n + 1)],
            ),
        ),
        shape=(n + 2,) * 2,
    ).tocsr()
    residual = graph - maximum_flow(graph, n, n + 1).flow
    cut = np.zeros(n + 2, bool)
    cut[sparse.csgraph.breadth_first_order(residual, n, return_predecessors=False)] = 1
    cut = cut[:n].copy()
    for value in [True, False]:
        ids = (cut[s] == value) & (cut[t] == value)
        g = sparse.coo_matrix(
            (np.ones(ids.sum()), (s[ids], t[ids])), shape=(n, n)
        ).tocsr()
        _, C = connected_components(g, directed=False)
        m = np.bincount(C[cut == value])
        cut[(cut == value) & (C != m.argmax())] = not value
    mark = cut[s] != cut[t]
    border = np.where(cut[s, None], edges, edges[:, ::-1])[mark]
    if len(trails(border)) != 1:
        raise ValueError("Expected a single closed contour around the mantle")
    return u, inv, cut, border


def trails(border):
    """Turn disjoint, directed edge sets into cycles, rejecting open junctions."""
    links = dict(border)
    if len(links) != len(border) or links.keys() != set(links.values()):
        raise ValueError("Ambiguous or open panel boundary")
    result = []
    while links:
        p, q = links.popitem()
        path = [p]
        while q != p:
            path.append(q)
            q = links.pop(q)
        result.append(path)
    return sorted(result, key=len, reverse=True)


def boot(a, u, iv):
    """Select the two components at ground level after cutting the ankles."""
    F = iv[a.faces]
    v = u[F]
    edges, (s, t) = paired_edges(F, len(u))
    shoe = v[:, :, 1].mean(1) < 0.165
    joined = shoe[s] & shoe[t]
    G = sparse.coo_matrix(
        (np.ones(joined.sum()), (s[joined], t[joined])), shape=(len(F), len(F))
    ).tocsr()
    _, C = connected_components(G, directed=False)
    shoe = np.isin(C, np.unique(C[v[:, :, 1].max(1) < 0.035]))
    border = np.where(shoe[s, None], edges, edges[:, ::-1])[shoe[s] != shoe[t]]
    if len(trails(border)) != 2:
        raise ValueError("Expected two separate boot rims")
    return shoe, border


def arc_lengths(P):
    vals = np.linalg.norm(np.diff(P, axis=0), axis=1)
    return np.r_[0, np.cumsum(vals) / vals.sum()]


def curve(t, x, p):
    return np.column_stack([np.interp(t, x, axis) for axis in p.T])


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-8)


def patch(P):
    """Bridge the same open U twice, once for each side of the separating cloth."""
    x, y, _ = P.T
    i, j = (
        np.flatnonzero(x > 0)[np.argmin(y[x > 0])],
        np.flatnonzero(x < 0)[np.argmin(y[x < 0])],
    )
    # Sharp turn at the rear corners of the lining.
    right = P[: i + 1][::-1]
    bottom = P[i : j + 1][::-1]
    left = P[j:]
    top = np.linspace(left[-1], right[-1], 11)
    top[:, 2] -= 0.018 * np.sin(np.linspace(0, np.pi, len(top)))
    L = arc_lengths(left)
    B = arc_lengths(bottom)
    R = arc_lengths(right)
    T = arc_lengths(top)
    u, t = np.meshgrid(np.linspace(0, 1, 25)[1:-1], np.linspace(0, 1, 48)[1:-1])
    U = np.concatenate(
        [np.ones(len(R) - 1), B[:0:-1], np.zeros(len(L)), T[1:-1], u.ravel()]
    )
    V = np.concatenate(
        [R[:0:-1], np.zeros(len(B) - 1), L, np.ones(len(T) - 2), t.ravel()]
    )
    # Parameter-space triangulation retains the irregular boundary samples.
    tris = Delaunay(np.column_stack([0.36 * U, V])).simplices
    t = t.ravel()[:, None]
    u = u.ravel()[:, None]
    ll = curve(t[:, 0], L, left)
    rr = curve(t[:, 0], R, right)
    lower = curve(u[:, 0], B, bottom)
    upper = curve(u[:, 0], T, top)
    blend = (1 - u) * ll + u * rr
    blend += (1 - t) ** 4 * (
        lower - ((1 - u) * bottom[0] + u * bottom[-1])
    ) + t**4 * (upper - ((1 - u) * top[0] + u * top[-1]))
    coords = np.vstack([P, top[1:-1], blend])
    # Arch the lining inside the cloak and the linen behind the waist.
    end = (np.sin(np.pi * U) ** 0.7) * np.minimum(0.99, 8 * np.minimum(V, 1 - V))
    # Slightly recessed silk and embossed vertical wool folds.
    for cape in (True, False):
        pos = coords.copy()
        if not cape:
            # Fold the linen down around the raised rear join to a free hem.
            below = curve(U, B, bottom)[:, 1]
            rim = np.minimum(V / 0.065, 1.0) * np.clip((1.0 - V) / 0.94, 0, 1) ** 2
            weight = rim * np.sin(np.pi * U) ** 0.52
            pos[:, 1] -= weight * np.maximum(0, below - 0.068)
            pos[:, 2] -= weight * (0.071 + 0.006 * np.cos(8 * np.pi * U))
        swatch = [251, 322, 247, 394] if cape else [171, 235, 70, 201]
        a, b, c, d = swatch
        phase = 6.5 if cape else 5
        pos[:, 2] += end * (
            (-0.024 if cape else 0.012) + 0.005 * np.sin(phase * U * 2 * np.pi)
        )
        pos[: len(P)] = P
        uv = np.column_stack([a + (b - a) * V, c + (d - c) * U]) / 900
        yield cape, pos, tris if cape else tris[:, ::-1], uv


def split(u, border):
    p = np.asarray(trails(border)[0])
    p = np.roll(p, -np.argmax(u[p, 1]))
    center = np.argmin(u[p, 1])
    i = np.flatnonzero(u[p[:center], 1] >= 1.12)[-1]
    j = np.flatnonzero(u[p[center:], 1] >= 1.12)[0] + center
    return p[i : j + 1]


def frame(v, f, uv):
    """Build fresh normals and handed tangents only for the new interior faces."""
    a, b, c = v[f].transpose(1, 0, 2)
    s, t = b - a, c - a
    cross = np.cross(s, t)
    norm = np.zeros_like(v)
    for col in f.T:
        np.add.at(norm, col, cross)
    norm = unit(norm)
    v0, v1, v2 = uv[f].transpose(1, 0, 2)
    p, q = v1 - v0, v2 - v0
    d = (p[:, 0] * q[:, 1] - p[:, 1] * q[:, 0])[:, None]
    U = s * q[:, 1:2] - t * p[:, 1:2]
    V = t * p[:, 0:1] - s * q[:, 0:1]
    axis = np.zeros_like(v)
    bitangent = axis.copy()
    for col in f.T:
        np.add.at(axis, col, U * np.sign(d))
        np.add.at(bitangent, col, V * np.sign(d))
    axis = unit(axis - (axis * norm).sum(1, keepdims=True) * norm)
    invalid = np.linalg.norm(axis, axis=1) < 0.9
    if np.any(invalid):
        alt = np.eye(3)[np.argmin(np.abs(norm[invalid]), axis=1)]
        axis[invalid] = unit(np.cross(norm[invalid], alt))
    signs = np.where(np.sum(np.cross(axis, bitangent) * norm, axis=1) < 0, -1.0, 1.0)
    return norm, np.column_stack([axis, signs])


def bootpanels(P, a):
    center = P.mean(0)
    side = "Left" if center[0] > 0 else "Right"
    m = a.transforms()
    ankle, knee = m[[a.names[side + "Foot"], a.names[side + "Leg"]], :3, 3]
    x, _, z = (P - center).T
    theta0 = np.arctan2(z[0], x[0])
    if np.mean(x * np.roll(z, -1) - z * np.roll(x, -1)) <= 0:
        raise ValueError("Reversed boot rim")
    n = len(x)
    i = np.arange(n)
    j = (i + 1) % n
    f = np.column_stack([i, j, np.full(n, n)])
    mid = center + np.array([0, 0.007, 0])
    coords = np.vstack([P, mid])
    uv = (np.array([831, 542]) + 95 * (coords[:, [0, 2]] - center[[0, 2]])) / 900
    yield False, coords, f, uv
    # Narrow fitted boots, with the rim beneath the skirt.
    h = np.array([0.185, 0.194, 0.203, 0.212, 0.221, 0.229, 0.234, 0.239])
    rad = np.array([0.033, 0.034, 0.035, 0.036, 0.037, 0.039, 0.039, 0.037])
    theta = theta0 + 2 * np.pi * i / n
    z0 = np.cos(theta)
    z1 = np.sin(theta)
    layers = [P]
    centers = []
    for y0, radius in zip(h, rad):
        ctr = ankle + (knee - ankle) * (y0 - ankle[1]) / (knee[1] - ankle[1])
        ctr += (
            center
            - (ankle + (knee - ankle) * (center[1] - ankle[1]) / (knee[1] - ankle[1]))
        ) * np.exp(-(y0 - center[1]) * 10)
        centers.append(ctr)
        layers.append(ctr + radius * np.column_stack([z0, np.zeros(n), 1.08 * z1]))
    pts = np.vstack(layers + [centers[-1]])
    ring = np.column_stack([j, i, i + n, i + n, j + n, j]).reshape(-1, 3)
    f = np.concatenate(
        [
            *(ring + n * k for k in range(len(h))),
            np.column_stack([j + n * len(h), i + n * len(h), np.full(n, len(pts) - 1)]),
        ]
    )
    uv = (
        np.array([831, 542])
        + np.column_stack([42 * (pts[:, 1] - 0.26), 63 * (pts[:, 0] - center[0])])
    ) / 900
    yield True, pts, f, uv


def armpits(u, border):
    """Limit each underarm dart to the join below the shoulder."""
    p = np.asarray(trails(border)[0])
    p = np.roll(p, -np.argmax(u[p, 1]))
    for side in (-1, 1):
        ids = np.flatnonzero((side * u[p, 0] > 0.183) & (u[p, 1] > 1.108))
        k = ids[np.argmin(u[p[ids], 1])]
        i = np.flatnonzero(u[p[:k], 1] >= 1.262)[-1]
        j = np.flatnonzero(u[p[k:], 1] >= 1.262)[0] + k
        yield p[i : j + 1]


def sleeve(P):
    """Round off both sides of the elbow to let it slide under the mantle."""
    low = np.argmin(P[:, 1])
    q = P[: low + 1][::-1]
    r = P[low:]
    A = arc_lengths(q)
    B = arc_lengths(r)
    t = np.linspace(0.075, 0.935, 14)
    s = np.linspace(0.12, 0.88, 6)
    u, h = np.meshgrid(s, t)
    u = u.ravel()
    h = h.ravel()
    # The elbow tip is triangular. Keep its samples inside both incident edges.
    u = 0.5 + (u - 0.5) * np.minimum(1, h / max(A[1], B[1]))
    U = np.concatenate([np.zeros(len(q) - 1), [0.5], np.ones(len(r) - 1), u])
    V = np.concatenate([A[:0:-1], [0.0], B[1:], h])
    tri = Delaunay(np.column_stack([0.49 * U, V])).simplices
    P1 = curve(h, A, q)
    P2 = curve(h, B, r)
    mid = P1 * (1 - u[:, None]) + P2 * u[:, None]
    axis = unit(np.cross(P2 - P1, 0.5 * (q[-1] + r[-1]) - q[0]))
    phase = (np.sin(np.pi * u) * np.sin(np.pi * h))[:, None]
    length = np.linalg.norm(P2 - P1, axis=1)[:, None]
    for coat in (True, False):
        pos = np.vstack([P, mid + length * axis * phase * (0.04 if coat else -0.2)])
        uv = (
            np.column_stack(
                [V * 51 + (257 if coat else 179), U * 58 + (285 if coat else 106)]
            )
            / 900
        )
        yield coat, pos, tri[:, ::-1] if coat else tri, uv


def free_arms(attrs, f, labels):
    """Flood from the hands below the shoulder after separating the sleeves."""
    pos = attrs["POSITION"]
    _, iv = np.unique(
        np.column_stack([pos, labels == CAPE]), axis=0, return_inverse=True
    )
    F = iv.ravel()[f]
    E = np.column_stack([F.ravel(), np.roll(F, 1, 1).ravel()])
    G = sparse.coo_matrix((np.ones(len(E)), E.T), shape=(iv.max() + 1,) * 2).tocsr()
    low = np.unique(iv.ravel()[pos[:, 1] < 1.262])
    _, C = connected_components(G[low][:, low], directed=False)
    arm = np.zeros(G.shape[0], bool)
    ids = np.unique(iv.ravel()[np.abs(pos[:, 0]) > 0.41])
    parts = np.unique(C[np.isin(low, ids)])
    if len(parts) != 2:
        raise ValueError("Sleeves are not independent")
    arm[low] = np.isin(C, parts)
    labels[arm[iv.ravel()]] = SLEEVE


def make(a, d):
    u, iv, cape, border = seam(a)
    cut = split(u, border)
    shoe, edge = boot(a, u, iv)
    f = a.faces.copy().astype(int)
    p = d["meshes"][0]["primitives"][0]
    attrs = {k: a.get(i).copy() for k, i in p["attributes"].items()}
    labels = np.full(len(a.v), BODY, int)
    for mask, kind in [(cape, CAPE), (shoe, BOOT)]:
        use = np.zeros(len(labels), bool)
        use[f[mask]] = True
        shared = use.copy()
        shared[f[~mask]] = False
        labels[shared] = kind
        dup = np.flatnonzero(use & ~shared)
        mapping = np.arange(len(labels))
        mapping[dup] = len(labels) + np.arange(len(dup))
        f[mask] = mapping[f[mask]]
        labels = np.r_[labels, np.full(len(dup), kind)]
        for k, values in attrs.items():
            attrs[k] = np.concatenate([values, values[dup]])

    def extra(kind, pos, tris, uv):
        nonlocal labels, f
        norm, tan = frame(pos, tris, uv)
        if not np.all(np.linalg.norm(norm, axis=1) > 0.999):
            raise ValueError("Degenerate interior panel")
        n = len(labels)
        labels = np.r_[labels, np.full(len(pos), kind)]
        f = np.vstack([f, n + tris])
        for k, new in zip(
            ("POSITION", "NORMAL", "TEXCOORD_0", "TANGENT", "JOINTS_0", "WEIGHTS_0"),
            (pos, norm, uv, tan, np.zeros((len(pos), 4)), np.zeros((len(pos), 4))),
        ):
            attrs[k] = np.concatenate([attrs[k], new.astype(attrs[k].dtype)])

    for coat, pos, tris, uv in patch(u[cut].astype(float)):
        extra(CAPE if coat else LINING, pos, tris, uv)
    for q in armpits(u, border):
        for coat, pos, tris, uv in sleeve(u[q].astype(float)):
            extra(CAPE if coat else SLEEVE, pos, tris, uv)
    for q in trails(edge):
        for shoes, pos, tris, uv in bootpanels(u[q].astype(float), a):
            extra(BOOT if shoes else LINING, pos, tris, uv)
    free_arms(attrs, f, labels)
    return attrs, f, labels

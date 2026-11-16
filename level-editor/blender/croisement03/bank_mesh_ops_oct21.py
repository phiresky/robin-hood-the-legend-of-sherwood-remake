"""Polygon-mesh operations for the bank geometry revision (pure numpy/scipy, no bpy).

A mesh is a dict with
  V    (n,3) world positions
  F    list of int arrays (polygon vertex ids, Blender loop order)
  UV   list of (k,2) arrays, per polygon corner
  MAT  int array per polygon (0 unclassified inferred surface, 1 exact-source atlas)
  ORIG int array per polygon: index of the source polygon in the approved worker, -1 when new
"""
from collections import defaultdict
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import spsolve
from scipy.ndimage import gaussian_filter1d

from bank_geometry_lib_oct21 import S, C, VIEW, project


def from_worker(m):
    UV = [m['uv'][s:s + t].copy() for s, t in zip(m['loop_start'], m['loop_total'])]
    F = [np.asarray(p, np.int64) for p in m['polys']]
    return {'V': m['world'].copy(), 'F': F, 'UV': UV, 'MAT': m['mat'].copy(), 'ORIG': np.arange(len(F))}


def subset(mesh, keep):
    keep = np.asarray(keep, bool)
    return {'V': mesh['V'], 'F': [f for f, k in zip(mesh['F'], keep) if k], 'UV': [u for u, k in zip(mesh['UV'], keep) if k],
            'MAT': mesh['MAT'][keep], 'ORIG': mesh['ORIG'][keep]}


def compact(mesh):
    used = np.unique(np.concatenate(mesh['F']))
    remap = -np.ones(len(mesh['V']), np.int64)
    remap[used] = np.arange(len(used))
    out = dict(mesh)
    out['V'] = mesh['V'][used]
    out['F'] = [remap[f] for f in mesh['F']]
    return out, remap


def edge_faces(F):
    e2f = defaultdict(list)
    for i, f in enumerate(F):
        for a, b in zip(f, np.roll(f, -1)):
            e2f[(min(a, b), max(a, b))].append(i)
    return e2f


def newell(P):
    n = np.zeros(3)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        n += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
    return n


def ear_clip_2d(Q):
    """Ear clipping of a simple polygon given CCW-or-CW 2D points. Returns index triples or None."""
    n = len(Q)
    idx = list(range(n))
    area = 0.5 * sum(Q[i][0] * Q[(i + 1) % n][1] - Q[(i + 1) % n][0] * Q[i][1] for i in range(n))
    sgn = 1 if area > 0 else -1
    tris = []
    guard = 0
    while len(idx) > 3 and guard < 10 * n * n:
        guard += 1
        found = False
        m = len(idx)
        for k in range(m):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % m]
            a, b, c = Q[i0], Q[i1], Q[i2]
            cr = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            scale = max(abs(b[0] - a[0]) + abs(b[1] - a[1]), abs(c[0] - b[0]) + abs(c[1] - b[1]), 1e-12)
            if abs(cr) <= 1e-9 * scale * scale:
                # collinear corner: drop it without a triangle when it is a straight pass-through
                if (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) > 0:
                    idx.pop(k)
                    found = True
                    break
                continue
            if cr * sgn <= 0:
                continue
            ok = True
            for j in idx:
                if j in (i0, i1, i2):
                    continue
                p = Q[j]
                d1 = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
                d2 = (c[0] - b[0]) * (p[1] - b[1]) - (c[1] - b[1]) * (p[0] - b[0])
                d3 = (a[0] - c[0]) * (p[1] - c[1]) - (a[1] - c[1]) * (p[0] - c[0])
                eps = 1e-9 * scale * scale
                if sgn * d1 > eps and sgn * d2 > eps and sgn * d3 > eps:
                    ok = False
                    break
            if ok:
                tris.append((i0, i1, i2))
                idx.pop(k)
                found = True
                break
        if not found:
            return None
    if len(idx) == 3:
        tris.append(tuple(idx))
    return tris


def triangulate_faces(mesh, which):
    """Ear-clip the selected polygons (projected on their Newell plane); others unchanged."""
    F, UV, MAT, ORIG = [], [], [], []
    for i, f in enumerate(mesh['F']):
        if not which[i] or len(f) == 3:
            F.append(f); UV.append(mesh['UV'][i]); MAT.append(mesh['MAT'][i]); ORIG.append(mesh['ORIG'][i])
            continue
        P = mesh['V'][f]
        n = newell(P)
        n /= max(np.linalg.norm(n), 1e-30)
        u = np.cross(n, [0, 0, 1] if abs(n[2]) < 0.9 else [1, 0, 0])
        u /= np.linalg.norm(u)
        v = np.cross(n, u)
        Q = [(float(p @ u), float(p @ v)) for p in P]
        tris = ear_clip_2d(Q)
        if tris is None:
            tris = [(0, k, k + 1) for k in range(1, len(f) - 1)]
        for t in tris:
            t = list(t)
            # keep the polygon winding: ear clip preserves orientation of the input loop
            F.append(f[t]); UV.append(mesh['UV'][i][t]); MAT.append(mesh['MAT'][i]); ORIG.append(mesh['ORIG'][i])
    return {'V': mesh['V'], 'F': F, 'UV': UV, 'MAT': np.array(MAT), 'ORIG': np.array(ORIG)}


def refine(mesh, region, max_len, rounds=12):
    """Split interior edges of the triangle region longer than max_len (both neighbours in region).

    Edges on the region boundary are never split, so no T-junction reaches faces outside the
    region. New vertices are edge midpoints with interpolated UVs (exact for projection UVs).
    """
    V = [*mesh['V']]
    F, UV, MAT, ORIG = list(mesh['F']), list(mesh['UV']), list(mesh['MAT']), list(mesh['ORIG'])
    REG = list(region)
    for _ in range(rounds):
        e2f = edge_faces(F)
        split = {}
        for e, fs in e2f.items():
            if len(fs) == 2 and REG[fs[0]] and REG[fs[1]]:
                a, b = e
                if np.linalg.norm(V[a] - V[b]) > max_len:
                    split[e] = None
        # region triangles that are too large but whose every edge lies on the region boundary
        # (e.g. bordered by exact-source faces) get a centroid vertex so they can refine further
        lock = set()
        for i, f in enumerate(F):
            if not REG[i] or len(f) != 3:
                continue
            es = [(min(a, b), max(a, b)) for a, b in zip(f, np.roll(f, -1))]
            if any(e in split for e in es):
                continue
            if max(np.linalg.norm(V[a] - V[b]) for a, b in es) > max_len:
                lock.add(i)
        if not split and not lock:
            break
        for e in split:
            a, b = e
            split[e] = len(V)
            V.append((V[a] + V[b]) / 2)
        nF, nUV, nMAT, nORIG, nREG = [], [], [], [], []
        for i, f in enumerate(F):
            if not REG[i] or len(f) != 3:
                nF.append(f); nUV.append(UV[i]); nMAT.append(MAT[i]); nORIG.append(ORIG[i]); nREG.append(REG[i])
                continue
            uv = UV[i]
            mids = []
            for k in range(3):
                a, b = f[k], f[(k + 1) % 3]
                mids.append(split.get((min(a, b), max(a, b))))
            ns = sum(m is not None for m in mids)
            if ns == 0 and i in lock:
                c = len(V)
                V.append((V[f[0]] + V[f[1]] + V[f[2]]) / 3)
                cuv = uv.mean(0)
                for k in range(3):
                    nF.append(np.array([f[k], f[(k + 1) % 3], c])); nUV.append(np.array([uv[k], uv[(k + 1) % 3], cuv]))
                    nMAT.append(MAT[i]); nORIG.append(ORIG[i]); nREG.append(True)
                continue
            if ns == 0:
                nF.append(f); nUV.append(uv); nMAT.append(MAT[i]); nORIG.append(ORIG[i]); nREG.append(True)
                continue
            # corner list with midpoints inserted, then fan from a midpoint/red pattern
            ring = []
            ruv = []
            for k in range(3):
                ring.append(f[k]); ruv.append(uv[k])
                if mids[k] is not None:
                    ring.append(mids[k]); ruv.append((uv[k] + uv[(k + 1) % 3]) / 2)
            ring = np.array(ring); ruv = np.array(ruv)
            tris = []
            if ns == 3:
                # red refinement: corners 0,2,4 ; mids 1,3,5
                tris = [(0, 1, 5), (1, 2, 3), (3, 4, 5), (1, 3, 5)]
            else:
                # fan from the first inserted midpoint (never collinear with its fan partners)
                q = len(ring)
                mpos = [p for p in range(q) if ring[p] in [m for m in mids if m is not None]][0]
                order = [(mpos + k) % q for k in range(q)]
                tris = [(order[0], order[k], order[k + 1]) for k in range(1, q - 1)]
            for t in tris:
                t = list(t)
                nF.append(ring[t]); nUV.append(ruv[t]); nMAT.append(MAT[i]); nORIG.append(ORIG[i]); nREG.append(True)
        F, UV, MAT, ORIG, REG = nF, nUV, nMAT, nORIG, nREG
    return {'V': np.array(V), 'F': F, 'UV': UV, 'MAT': np.array(MAT), 'ORIG': np.array(ORIG)}, np.array(REG)


def screen_cotan_laplacian(mesh, faces, aniso=0.0):
    """Graph Laplacian with clipped cotangent weights computed in source-screen coordinates.

    aniso > 0 strengthens horizontal (screen-row) coupling so that relief on the exact-source
    boundary propagates along the horizontal strata seen in the source instead of radially."""
    scr = project(mesh['V'])[:, :2]
    rows, cols, vals = [], [], []
    for i in faces:
        f = mesh['F'][i]
        if len(f) != 3:
            for k in range(1, len(f) - 1):
                tri = [f[0], f[k], f[k + 1]]
                _cot(scr, tri, rows, cols, vals, aniso)
            continue
        _cot(scr, f, rows, cols, vals, aniso)
    n = len(mesh['V'])
    Wm = coo_matrix((vals, (rows, cols)), shape=(n, n)).tocsr()
    Wm = (Wm + Wm.T) * 0.5
    d = np.asarray(Wm.sum(1)).ravel()
    L = coo_matrix((d, (np.arange(n), np.arange(n))), shape=(n, n)).tocsr() - Wm
    return L, d


def _cot(scr, tri, rows, cols, vals, aniso=0.0):
    for k in range(3):
        i, j, o = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        a = scr[i] - scr[o]
        b = scr[j] - scr[o]
        cr = abs(a[0] * b[1] - a[1] * b[0])
        w = (a @ b) / max(cr, 1e-9)
        w = float(np.clip(w, 0.05, 20.0))
        e = scr[j] - scr[i]
        w *= 1.0 + aniso * e[0] ** 2 / max(e @ e, 1e-12)
        rows += [i, j]; cols += [j, i]; vals += [w * 0.5, w * 0.5]


def biharmonic_depth(mesh, faces, free, row_ok=None, aniso=0.0, hint=None, hint_conf=None, hint_w=0.0):
    """Move free vertices only along the source view ray so that the screen-space bilaplacian of
    view depth is minimal, with every other vertex of the region fixed. Returns new V.

    hint (per vertex depth offsets) with confidence hint_conf: second solve that pulls free
    vertices towards (membrane solution + hint) with weight hint_w * conf.
    """
    V = mesh['V']
    L, deg = screen_cotan_laplacian(mesh, faces, aniso)
    n = len(V)
    depth = V @ VIEW
    inreg = deg > 0
    free = np.asarray(free, bool) & inreg
    rows = np.nonzero(inreg & (np.asarray(row_ok, bool) if row_ok is not None else True))[0]
    Lr = L[rows]
    fi = np.nonzero(free)[0]
    ci = np.nonzero(~free)[0]
    A = Lr[:, fi]
    b = -(Lr[:, ci] @ depth[ci])
    AtA = (A.T @ A).tocsc()
    Atb = A.T @ b
    AtA = AtA + 1e-9 * coo_matrix((np.ones(len(fi)), (np.arange(len(fi)), np.arange(len(fi)))), shape=AtA.shape).tocsc()
    d_new = spsolve(AtA, Atb)
    if hint is not None and hint_w > 0:
        c = hint_w * np.asarray(hint_conf, float)[fi]
        D = coo_matrix((c, (np.arange(len(fi)), np.arange(len(fi)))), shape=AtA.shape).tocsc()
        d_new = spsolve(AtA + D, Atb + c * (d_new + np.asarray(hint, float)[fi]))
    out = V.copy()
    out[fi] = V[fi] + (d_new - depth[fi])[:, None] * VIEW
    return out


def boundary_cycles(F, Vpos):
    """Ordered boundary cycles as lists of half-edges (a, b) in face winding order."""
    e2f = edge_faces(F)
    half = {}
    for i, f in enumerate(F):
        for a, b in zip(f, np.roll(f, -1)):
            if len(e2f[(min(a, b), max(a, b))]) == 1:
                half.setdefault(int(a), []).append(int(b))
    used = set()
    cycles = []
    for a0 in list(half):
        for b0 in half[a0]:
            if (a0, b0) in used:
                continue
            cyc = []
            a, b = a0, b0
            while (a, b) not in used:
                used.add((a, b))
                cyc.append((a, b))
                outs = [c for c in half.get(b, []) if (b, c) not in used]
                if not outs:
                    break
                if len(outs) > 1:
                    # pinch vertex: take the sharpest turn (keeps cycles simple)
                    d0 = Vpos[b, :2] - Vpos[a, :2]
                    def ang(c):
                        d1 = Vpos[c, :2] - Vpos[b, :2]
                        return np.arctan2(d0[0] * d1[1] - d0[1] * d1[0], d0 @ d1)
                    outs.sort(key=ang)
                a, b = b, outs[0]
            cycles.append(cyc)
    return cycles


def smooth_cycle(P, sigma):
    return np.stack([gaussian_filter1d(P[:, k], sigma, mode='wrap') for k in range(P.shape[1])], 1)


def _seg_tri(P0, P1, A, B, Cc, eps=1e-9):
    """Vectorised segment (P0,P1) vs triangle (A,B,Cc) intersection test (Moller-Trumbore)."""
    d = P1 - P0
    e1, e2 = B - A, Cc - A
    p = np.cross(d, e2)
    det = np.einsum('ij,ij->i', e1, p)
    ok = np.abs(det) > eps
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    t0 = P0 - A
    u = np.einsum('ij,ij->i', t0, p) * inv
    q = np.cross(t0, e1)
    v = np.einsum('ij,ij->i', d, q) * inv
    t = np.einsum('ij,ij->i', e2, q) * inv
    return ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t >= 0) & (t <= 1)


def tri_tri_pairs(TA, TB, chunk=200000):
    """Index pairs (i, j) of intersecting triangles TA[i] (n,3,3) and TB[j] (m,3,3)."""
    loA, hiA = TA.min(1), TA.max(1)
    loB, hiB = TB.min(1), TB.max(1)
    out = []
    order = np.argsort(loB[:, 0])
    sl = loB[order, 0]
    for i in range(len(TA)):
        k = np.searchsorted(sl, hiA[i, 0], side='right')
        cand = order[:k]
        cand = cand[(hiB[cand] >= loA[i]).all(1) & (loB[cand] <= hiA[i]).all(1)]
        if not len(cand):
            continue
        A = np.repeat(TA[i][None], len(cand), 0)
        Bt = TB[cand]
        hit = np.zeros(len(cand), bool)
        for a, b in ((0, 1), (1, 2), (2, 0)):
            hit |= _seg_tri(A[:, a], A[:, b], Bt[:, 0], Bt[:, 1], Bt[:, 2])
            hit |= _seg_tri(Bt[:, a], Bt[:, b], A[:, 0], A[:, 1], A[:, 2])
        out.extend((i, int(j)) for j in cand[hit])
    return out

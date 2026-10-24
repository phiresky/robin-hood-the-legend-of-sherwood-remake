"""Ninth round (v9) for the context masses 094/095/096 under gallery-v8/user-approval-oct23-v1.json
("all as recommended"; held-card decisions):

  * 094: TRIM at boulder 062 (the mass ends at the boulder's plan outline, wall inside the boulder)
    and the DROP hole over 053's assigned exact stone is closed by a hidden cap set behind 053's
    stone (inside 053, behind every approved bank surface in the original camera).
  * 095: the 094 DROP decision applies (faces first hit on 053's assigned exact stone are dropped,
    not receded into 055) and the hole is closed the same way.
  * 096: TRIM at boulders 062/085/086 with the mesh top sloping down to the boulder tops over the
    trimmed flank (no cliff above a boulder). Mesh only: descriptor/gameplay heights unchanged.

Usage: python3 revise_bank_geometry_v9_oct23.py <revision dir> <stage dir (must not exist)>

052/053/054: stage-v6 files copied unchanged. 097 (approved in v8): stage-v8 file copied unchanged.

Mass construction (094-096): the v5 neighbour-wrapping heightfield, except that trimmed boulders
are not wrapped by a round collar (v8 for 096: the collar of a long boxy boulder cut far outside
the boulder and left tall cliffs and stair-stepped edges). Instead each trimmed boulder's convex
plan outline, inset by INSET, is inserted into the heightfield sample set as an exact cut line;
samples inside it are removed; every sample is limited by the boulder envelope
    z <= top_b(q) + SLOPE * dist(p, outline_b)
(q = nearest outline point, top_b = the boulder's convex-hull top surface), so at the cut the mass
is never higher than the boulder top next to it. Every open edge above the ground gets a vertical
skirt to z = 0 (at a cut it stands inside the boulder) and every ground cycle is capped.
Trunk/055 columns keep the v5 collar tubes (collar inside the column).

Hidden cap (094/095): the DROP hole edges are split to <= 0.8 px in original-camera screen space
(the adjacent mass faces are fanned), the hole is triangulated in screen space (Delaunay of the rim
and a 1 px interior grid, conforming to the rim; ear clip as fallback), and the cap's interior
depths are an obstacle membrane: max(need, mean of neighbours) with need = 053's assigned exact
stone depth + CAP_MARGIN. Rim vertices next to stone pixels recede along their own view rays
behind the stone (smoothed along the rim), the kept vertices one/two edges out by RIM_FALLOFF of
that; every move is a depth increase at a fixed screen position, so no footprint changes and
nothing comes in front of the stone. Where a rim-adjacent cap triangle would still be first hit on
stone, the adjacent mass faces are dropped too (hole grows) and the cap is rebuilt.

Flank clean-up (all three): dry-run flank pit samples (> PIT_DEPTH below their neighbours, outside
the top polygon; kept next to stone pixels for DROP masses) are removed, flank heights get a light
Laplacian smoothing (axis-grid saw-tooth on diagonal outlines), and flank noise is capped at
NOISE_ABS (v4 scales it by the top height: 096 is twice as high as the others).

Penetration depth: the v8 dense metric (game units, neighbour convex hulls, <= 2).
"""
import sys, json, shutil
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree, ConvexHull, Delaunay
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import project, unproject, rasterize, C
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v4_oct22 as v4
import revise_bank_geometry_v5_oct23 as v5
import revise_bank_geometry_v7_oct23 as v7
import revise_bank_geometry_v8_oct23 as v8

ALL, BANKS, CONTEXT = v1.ALL, v1.BANKS, v1.CONTEXT
LIMIT = v7.LIMIT
G = v7.G
BOULDERS = ('group-062|building-062', 'group-062|building-085', 'group-062|building-086')
CUTS = {'building-094.001': ('group-062|building-062',), 'building-095.001': ('group-062|building-062',), 'building-096.001': BOULDERS}
DROP = {'building-094.001', 'building-095.001'}
REVISED = ('building-094.001', 'building-095.001', 'building-096.001')
INSET = 0.6
SLOPE = 0.8
CAP_MARGIN = 1.0
PIT_DEPTH = 6.0  # Blender z below the neighbour median that marks a flank pit sample
MAX_EXTRA_LIFT = 6.0
RIM_FALLOFF = (0.6, 0.3)  # fraction of the rim recession applied one and two edges out
RIM_SMOOTH = 3  # loop vertices (each ~0.8 px) of the rim recession smoothing radius
FLANK_SMOOTH_ITERS = 12
NOISE_ABS = 6.0  # max flank noise amplitude (Blender z); v4 scales noise by the top height  # view-depth units a cap vertex may be lifted above the obstacle membrane
RHP = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json')
DECISION = {'building-094.001': 'TRIM_AT_BOULDER_062 + DROP over 053 stone + HIDDEN_CAP behind 053 stone',
            'building-095.001': 'DROP over 053 stone + HIDDEN_CAP behind 053 stone',
            'building-096.001': 'TRIM_AT_BOULDERS 062/085/086 + MESH_TOP_SLOPES_TO_BOULDER_TOPS'}


# ---------------------------------------------------------------- boulder cut geometry
def _ccw(P):
    a = 0.5 * np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])
    return P if a > 0 else P[::-1]


def convex_inset(ring, inset, merge=1.0):
    """Inward offset of a convex polygon (edges moved inward by `inset`, corners re-intersected)."""
    ring = _ccw(ring)
    keep = [ring[0]]
    for p in ring[1:]:
        if np.linalg.norm(p - keep[-1]) > merge:
            keep.append(p)
    if np.linalg.norm(keep[-1] - keep[0]) <= merge:
        keep.pop()
    P = np.array(keep)
    n = len(P)
    lines = []
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        t = (b - a) / np.linalg.norm(b - a)
        left = np.array([-t[1], t[0]])
        lines.append((a + left * inset, t))
    out = []
    for i in range(n):
        (p0, t0), (p1, t1) = lines[i - 1], lines[i]
        M = np.array([t0, -t1]).T
        s = np.linalg.solve(M, p1 - p0)
        out.append(p0 + t0 * s[0])
    return np.array(out)


def boulder_cut(neigh, key, inset=INSET):
    P = neigh[key].reshape(-1, 3)
    h2 = ConvexHull(P[:, :2])
    ring = convex_inset(P[h2.vertices, :2], inset)
    h3 = ConvexHull(P)
    up = h3.equations[h3.equations[:, 2] > 1e-3]

    def top(q):
        z = -(q[:, :1] * up[:, 0] + q[:, 1:2] * up[:, 1] + up[:, 3]) / up[:, 2]
        return z.min(1)
    return {'key': key, 'ring': ring, 'path': MPath(ring), 'top': top}


def seg_nearest(p, ring):
    """Nearest point on the closed polyline `ring` and the distance, for points p (m,2)."""
    a, b = ring, np.roll(ring, -1, 0)
    ab = b - a
    t = np.clip(np.einsum('mkj,kj->mk', p[:, None] - a[None], ab) / np.maximum((ab ** 2).sum(1), 1e-12), 0, 1)
    q = a[None] + t[..., None] * ab[None]
    d = np.linalg.norm(p[:, None] - q, axis=2)
    j = d.argmin(1)
    return q[np.arange(len(p)), j], d[np.arange(len(p)), j]


def envelope(p, cuts, slope=SLOPE, spacing=0.5):
    """Boulder envelope height at plan points p: min over the EXPOSED outline points q of the cut
    boulders (outline parts inside another cut boulder do not count) of top(q) + slope * |p - q|."""
    Q, Z = [], []
    for i, c in enumerate(cuts):
        q = resample(c['ring'], spacing)
        ok = np.ones(len(q), bool)
        for j, o in enumerate(cuts):
            if j != i:
                ok &= ~o['path'].contains_points(q)
        Q.append(q[ok])
        Z.append(c['top'](q[ok]))
    Q, Z = np.vstack(Q), np.concatenate(Z)
    d, j = cKDTree(Q).query(p, k=min(256, len(Q)))
    return (Z[j] + slope * d).min(1)


def resample(ring, spacing):
    out = []
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        n = max(1, int(np.ceil(np.linalg.norm(b - a) / spacing)))
        out += [a + (b - a) * k / n for k in range(n)]
    return np.array(out)


# ---------------------------------------------------------------- mass
def build_top(Bw, params, hidden_fn, tree, seed, clouds, cuts, pit_keep=None):
    """v5 wrap_mass top surface with collar tubes for `clouds` (trunks/055) and exact boulder cuts.
    Returns the open top surface (V, F) and a report."""
    if 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1]) < 0:
        Bw = Bw[::-1]
    dry, rep0 = v4.hf_mass(Bw, params, hidden_fn, tree, seed, trim=False)
    surfV = dry['V']
    surf_faces = [f for f, sm in zip(dry['F'], dry['SMOOTH']) if sm]
    pts2 = surfV[np.unique(np.concatenate(surf_faces)), :]
    pits = 0
    if params.get('drop_pits', True):
        pts2, pits = drop_flank_pits(pts2, Bw, keep_mask=pit_keep)
    foot = Footprint(surfV, surf_faces)
    # collar tubes (v5) for the non-trimmed neighbour columns
    tubes = []
    zmax_mass = pts2[:, 2].max() + params['clearance']
    lo, hi = pts2[:, :2].min(0), pts2[:, :2].max(0)
    tri0 = Delaunay(pts2[:, :2])
    from scipy.cluster.hierarchy import fcluster, linkage
    for key, cl in clouds.items():
        sel = (cl[:, 0] > lo[0] - 2) & (cl[:, 0] < hi[0] + 2) & (cl[:, 1] > lo[1] - 2) & (cl[:, 1] < hi[1] + 2) & (cl[:, 2] < zmax_mass)
        if sel.sum() < 6:
            continue
        c = cl[sel]
        simp = tri0.find_simplex(c[:, :2])
        inside = simp >= 0
        if not inside.any():
            continue
        T = tri0.transform[simp[inside]]
        r = np.einsum('ijk,ik->ij', T[:, :2], c[inside, :2] - T[:, 2])
        wts = np.c_[r, 1 - r.sum(1)]
        hz = (pts2[tri0.simplices[simp[inside]], 2] * wts).sum(1)
        conflict = c[inside][c[inside, 2] < hz + params['clearance']]
        if len(conflict) < 6:
            continue
        if len(conflict) > 4000:
            conflict = conflict[np.random.default_rng(0).choice(len(conflict), 4000, replace=False)]
        lab = fcluster(linkage(conflict[:, :2], 'single'), 2.5 * params['grid'], 'distance') if len(conflict) > 1 else np.ones(1, int)
        for l in np.unique(lab):
            cc = conflict[lab == l]
            if len(cc) < 4:
                continue
            tubes.append({'neighbour': key, 'ring': v5.collar(cc[:, :2].mean(0), cc[:, :2], params['clearance'], params['collar_angles'])})
    # samples: drop those inside collars or cuts (or within half a grid step of a cut line)
    pts = pts2.copy()
    keep = np.ones(len(pts), bool)
    for t in tubes:
        keep &= ~MPath(t['ring']).contains_points(pts[:, :2], radius=-0.5)
    for c in cuts:
        keep &= ~c['path'].contains_points(pts[:, :2])
        keep &= seg_nearest(pts[:, :2], c['ring'])[1] > 0.5 * params['grid']
    pts = pts[keep]
    ztree = cKDTree(pts[:, :2])

    def idw(q):
        d, j = ztree.query(q, k=3)
        w = 1 / np.maximum(d, 1e-6)
        return (pts[j, 2] * w).sum(1) / w.sum(1)
    extra = []
    for t in tubes:
        extra.append(np.c_[t['ring'], idw(t['ring'])])
    cut_samples = 0
    for i, c in enumerate(cuts):
        q = resample(c['ring'], params['grid'] / 2)
        ok = foot.contains(q)
        for j, o in enumerate(cuts):
            if j != i:
                ok &= ~o['path'].contains_points(q)
        for t in tubes:
            ok &= ~MPath(t['ring']).contains_points(q)
        q = q[ok]
        cut_samples += len(q)
        if len(q):
            extra.append(np.c_[q, idw(q)])
    allp = np.vstack([pts] + extra) if extra else pts
    tri = Delaunay(allp[:, :2]).simplices
    cen = allp[tri, :2].mean(1)
    sel = foot.contains(cen)
    for t in tubes:
        sel &= ~MPath(t['ring']).contains_points(cen)
    for c in cuts:
        sel &= ~c['path'].contains_points(cen)
    L = np.max([np.linalg.norm(allp[tri[:, a], :2] - allp[tri[:, b], :2], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 0)
    sel &= L < 4 * params['grid']
    tri = tri[sel]
    V = allp.copy()
    z_before = V[:, 2].copy()
    if cuts:
        V[:, 2] = np.minimum(V[:, 2], envelope(V[:, :2], cuts))
    V[:, 2] = np.maximum(V[:, 2], 0.0)
    F = []
    for a, b, c in tri:
        if (V[b, 0] - V[a, 0]) * (V[c, 1] - V[a, 1]) - (V[b, 1] - V[a, 1]) * (V[c, 0] - V[a, 0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
    F = largest_piece(F, len(V))
    smoothed = smooth_flank(V, F, Bw, cuts)
    rep = dict(rep0)
    rep.update({'flank_vertices_smoothed': smoothed, 'flank_smoothing_iterations': FLANK_SMOOTH_ITERS, 'flank_pit_samples_removed': pits, 'collar_tubes': len(tubes), 'tube_neighbours': sorted({t['neighbour'] for t in tubes}),
                'boulder_cuts': [c['key'] for c in cuts], 'cut_line_samples': cut_samples, 'cut_inset_blender_units': INSET,
                'envelope_slope_z_per_plan_unit': SLOPE,
                'max_mesh_top_lowering_by_envelope_game_units': float(((z_before - V[:, 2]) * C).max()) if cuts else 0.0,
                'vertices_lowered_by_envelope': int(((z_before - V[:, 2]) > 1e-6).sum()) if cuts else 0})
    return {'V': V, 'F': F}, rep


class Footprint:
    """Plan footprint of a triangle surface as an occupancy raster (cell `res`, dilated by one
    cell). The v5 footprint took the first boundary cycle of the dry-run surface, which is not
    the outer outline when the surface boundary has pinch vertices; for 096 that cut the whole
    north-west shoulder off along a stair-stepped line."""

    def __init__(self, V, F, res=0.5):
        from scipy.ndimage import binary_dilation
        P = V[:, :2]
        self.lo = P.min(0) - 2
        self.res = res
        shape = tuple((np.ceil((P.max(0) + 2 - self.lo) / res)).astype(int) + 1)
        occ = np.zeros(shape, bool)
        for f in F:
            t = P[f]
            lo = np.floor((t.min(0) - self.lo) / res).astype(int)
            hi = np.ceil((t.max(0) - self.lo) / res).astype(int)
            gx, gy = np.mgrid[lo[0]:hi[0] + 1, lo[1]:hi[1] + 1]
            q = np.c_[gx.ravel(), gy.ravel()] * res + self.lo
            a, b, c = t
            d = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(d) < 1e-12:
                continue
            u = ((b[0] - q[:, 0]) * (c[1] - q[:, 1]) - (b[1] - q[:, 1]) * (c[0] - q[:, 0])) / d
            v = ((c[0] - q[:, 0]) * (a[1] - q[:, 1]) - (c[1] - q[:, 1]) * (a[0] - q[:, 0])) / d
            ins = (u >= -1e-6) & (v >= -1e-6) & (1 - u - v >= -1e-6)
            occ[gx.ravel()[ins], gy.ravel()[ins]] = True
        self.occ = binary_dilation(occ, iterations=2)

    def contains(self, q):
        ij = np.round((q - self.lo) / self.res).astype(int)
        ok = (ij >= 0).all(1) & (ij[:, 0] < self.occ.shape[0]) & (ij[:, 1] < self.occ.shape[1])
        out = np.zeros(len(q), bool)
        out[ok] = self.occ[ij[ok, 0], ij[ok, 1]]
        return out


def drop_flank_pits(P, Bw, depth=PIT_DEPTH, rounds=3, keep_mask=None):
    """Remove flank samples (outside the descriptor top polygon) that lie more than `depth` below
    the median of their 8 plan neighbours. They come from the dry-run flank toe ring crossing the
    neighbouring flank at concave outline corners and read as dark slashes/pits on the flank."""
    top = MPath(Bw[:, :2]).contains_points(P[:, :2], radius=0.5) | MPath(Bw[::-1, :2]).contains_points(P[:, :2], radius=0.5)
    if keep_mask is not None:
        # DROP masses: samples over (or next to) assigned exact-stone pixels stay (the DROP hole
        # must stay a closed cycle inside the outline)
        pr = project(P)
        H_, W_ = keep_mask.shape
        px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W_ - 1)
        py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H_ - 1)
        top = top | keep_mask[py, px]
    removed = 0
    for _ in range(rounds):
        _, j = cKDTree(P[:, :2]).query(P[:, :2], k=9)
        med = np.median(P[j[:, 1:], 2], 1)
        pit = (P[:, 2] < med - depth) & ~top
        if not pit.any():
            break
        removed += int(pit.sum())
        P, top = P[~pit], top[~pit]
    return P, removed


def smooth_flank(V, F, Bw, cuts, iters=None, lam=0.5):
    """Laplacian smoothing of the flank heights (vertices outside the descriptor top polygon, not on
    an open edge): the dry-run flank is sampled on an axis grid, so on a diagonal outline (096) the
    contours saw-tooth and the smooth-shaded flank shows slope-direction streaks. The descriptor
    top, the outline, collar rims and cut lines stay fixed; the boulder envelope is re-applied."""
    from scipy.sparse import coo_matrix
    iters = FLANK_SMOOTH_ITERS if iters is None else iters
    T = np.array(F)
    rows = np.concatenate([T[:, k] for k in (0, 1, 2, 1, 2, 0)])
    cols = np.concatenate([T[:, k] for k in (1, 2, 0, 0, 1, 2)])
    A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(V), len(V))).tocsr()
    A.data[:] = 1.0
    deg = np.asarray(A.sum(1)).ravel()
    bnd = np.zeros(len(V), bool)
    for cy in ops.boundary_cycles(F, V):
        for a, b in cy:
            bnd[a] = bnd[b] = True
    top = MPath(Bw[:, :2]).contains_points(V[:, :2], radius=1.0) | MPath(Bw[::-1, :2]).contains_points(V[:, :2], radius=1.0)
    mov = (deg > 0) & ~bnd & ~top
    z = V[:, 2].copy()
    for _ in range(iters):
        avg = (A @ z) / np.maximum(deg, 1)
        z = np.where(mov, (1 - lam) * z + lam * avg, z)
    if cuts:
        z = np.minimum(z, envelope(V[:, :2], cuts))
    V[:, 2] = np.maximum(z, 0.0)
    return int(mov.sum())


def largest_piece(F, nv):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    rows, cols = [], []
    for f in F:
        rows += [f[0], f[1]]
        cols += [f[1], f[2]]
    _, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nv, nv)), directed=False)
    big = np.bincount(lab[np.concatenate(F)]).argmax()
    return [f for f in F if lab[f[0]] == big]


def walls_to_ground(V, F):
    """Vertical skirt from every open edge above the ground down to z = 0 (inside the boulder at a
    cut, inside the column at a collar, at the toe it is degenerate and skipped)."""
    cyc = ops.boundary_cycles(F, V)
    V = V.copy()
    newF = []
    ground = {}

    def g(v):
        if V[v, 2] <= 0.05:
            V[v, 2] = 0.0
            return v
        if v not in ground:
            ground[v] = len(V) + len(ground)
        return ground[v]
    for cy in cyc:
        for a, b in cy:
            a0, b0 = g(a), g(b)
            if a0 != a:
                newF.append(np.array([b, a, a0]))
            if b0 != b:
                newF.append(np.array([b, a0, b0]))
    if ground:
        gv = sorted(ground, key=ground.get)
        V = np.vstack([V, np.c_[V[gv, :2], np.zeros(len(gv))]])
    return V, newF


def cap_ground(V, F):
    """Cap every open cycle on the ground (reversed so the cap faces down)."""
    cyc = ops.boundary_cycles(F, V)
    capped, open_left = 0, 0
    newF = []
    for cy in cyc:
        vs = [a for a, b in cy]
        if V[vs, 2].max() > 0.05:
            open_left += 1
            continue
        V[vs, 2] = 0.0
        poly = vs[::-1]
        tr = ops.ear_clip_2d([tuple(V[v][:2]) for v in poly])
        if tr is None:
            open_left += 1
            continue
        for a, b, c in tr:
            newF.append(np.array([poly[a], poly[b], poly[c]]))
        capped += 1
    return newF, capped, open_left


# ---------------------------------------------------------------- hidden cap (screen space)
def _orient(P, a, b, c):
    return (P[b, 0] - P[a, 0]) * (P[c, 1] - P[a, 1]) - (P[b, 1] - P[a, 1]) * (P[c, 0] - P[a, 0])


def _incircle(P, a, b, c, d):
    m = np.array([[P[a, 0] - P[d, 0], P[a, 1] - P[d, 1], (P[a, 0] - P[d, 0]) ** 2 + (P[a, 1] - P[d, 1]) ** 2],
                  [P[b, 0] - P[d, 0], P[b, 1] - P[d, 1], (P[b, 0] - P[d, 0]) ** 2 + (P[b, 1] - P[d, 1]) ** 2],
                  [P[c, 0] - P[d, 0], P[c, 1] - P[d, 1], (P[c, 0] - P[d, 0]) ** 2 + (P[c, 1] - P[d, 1]) ** 2]])
    return np.linalg.det(m)


def lawson(A, tris, passes=30):
    tris = [list(t) for t in tris]
    for _ in range(passes):
        e2t = {}
        for i, t in enumerate(tris):
            for k in range(3):
                e2t.setdefault((t[k], t[(k + 1) % 3]), i)
        flipped = 0
        done = set()
        for (a, b), i in list(e2t.items()):
            j = e2t.get((b, a))
            if j is None or i in done or j in done:
                continue
            ti, tj = tris[i], tris[j]
            c = [v for v in ti if v not in (a, b)][0]
            d = [v for v in tj if v not in (a, b)][0]
            s = np.sign(_orient(A, a, b, c))
            if s * _incircle(A, a, b, c, d) <= 1e-9:
                continue
            n1, n2 = (a, d, c), (d, b, c)
            if np.sign(_orient(A, *n1)) != s or np.sign(_orient(A, *n2)) != s:
                continue
            tris[i], tris[j] = list(n1), list(n2)
            done.update((i, j))
            flipped += 1
        if not flipped:
            break
    return [tuple(t) for t in tris]


def densify_hole(V, F, loop, step=0.8):
    """Split every hole edge longer than `step` px (original-camera screen) by inserting points on
    it and fanning the adjacent mass face, so the cap triangulation can conform to the hole."""
    V = list(V)
    F = list(F)
    where = {}
    for i, f in enumerate(F):
        for k in range(len(f)):
            where[(int(f[k]), int(f[(k + 1) % len(f)]))] = i
    out = []
    for k, a in enumerate(loop):
        b = loop[(k + 1) % len(loop)]
        out.append(a)
        pa, pb = np.asarray(V[a]), np.asarray(V[b])
        L = np.linalg.norm(project(pa)[:2] - project(pb)[:2])
        n = int(np.ceil(L / step))
        if n <= 1:
            continue
        fi = where[(a, b)]
        f = [int(v) for v in F[fi]]
        c = [v for v in f if v not in (a, b)][0]
        mids = []
        for j in range(1, n):
            mids.append(len(V))
            V.append(pa + (pb - pa) * j / n)
        chain = [a] + mids + [b]
        F[fi] = np.array([chain[0], chain[1], c])
        touched = [fi]
        for j in range(1, len(chain) - 1):
            touched.append(len(F))
            F.append(np.array([chain[j], chain[j + 1], c]))
        for i in touched:
            f = F[i]
            for q in range(3):
                where[(int(f[q]), int(f[(q + 1) % 3]))] = i
        out += mids
    return np.array(V), F, out


def screen_triangulation(Q, spacing=1.0):
    """Conforming screen-space triangulation of the simple polygon Q (boundary points first):
    Delaunay of the boundary and an interior grid; None if a boundary edge is missing."""
    path = MPath(Q)
    lo, hi = Q.min(0), Q.max(0)
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], spacing), np.arange(lo[1], hi[1], spacing))
    g = np.c_[gx.ravel(), gy.ravel()]
    g = g[path.contains_points(g)]
    if len(g):
        g = g[cKDTree(Q).query(g)[0] > 0.6 * spacing]
    P = np.vstack([Q, g])
    tri = Delaunay(P).simplices
    tri = tri[path.contains_points(P[tri].mean(1))]
    tri = tri[np.abs([_orient(P, *t) for t in tri]) > 1e-6]
    nb = len(Q)
    E = {(min(t[k], t[(k + 1) % 3]), max(t[k], t[(k + 1) % 3])) for t in tri for k in range(3)}
    if not all((min(i, (i + 1) % nb), max(i, (i + 1) % nb)) in E for i in range(nb)):
        return None
    sgn = np.sign(0.5 * np.sum(Q[:, 0] * np.roll(Q[:, 1], -1) - np.roll(Q[:, 0], -1) * Q[:, 1]))
    T = []
    for t in tri:
        if np.sign(_orient(P, *t)) != sgn:
            t = t[[0, 2, 1]]
        T.append(t)
    return P, np.array(T)


def hidden_cap(V, loop, need_depth):
    """Cap for the hole cycle `loop` (vertex ids in the mesh's half-edge order) in original-camera
    screen space; interior depths by an obstacle membrane over need_depth (per pixel, inf = free).
    Returns (new vertex positions, cap faces (global ids), offending boundary vertex ids, pixels)."""
    from scipy.ndimage import maximum_filter
    poly = loop[::-1]
    scr = project(V[poly])
    nb = len(poly)
    H, W = need_depth.shape
    nd = np.where(np.isfinite(need_depth), need_depth, -np.inf)
    nd3 = maximum_filter(nd, size=3)
    # hole rim: a rim vertex next to stone pixels recedes along its own view ray behind the stone
    # (screen position and the kept faces' footprints unchanged; they only get deeper)
    bx = np.clip(np.floor(scr[:, 0]).astype(int), 0, W - 1)
    by = np.clip(np.floor(scr[:, 1]).astype(int), 0, H - 1)
    # smoothed along the loop (moving max, then moving mean) so the rim does not saw-tooth
    tgt = np.maximum(scr[:, 2], nd3[by, bx])
    k = RIM_SMOOTH
    M = np.max([np.roll(tgt, j) for j in range(-2 * k, 2 * k + 1)], 0)
    A = np.mean([np.roll(M, j) for j in range(-k, k + 1)], 0)
    rim = np.maximum(scr[:, 2], np.where(np.isfinite(A), A, tgt))
    rim_recession = float((rim - scr[:, 2]).max())
    scr[:, 2] = rim
    V = V.copy()
    V[poly] = unproject(scr[:, 0], scr[:, 1], scr[:, 2])
    res = screen_triangulation(scr[:, :2])
    if res is None:
        tr = ops.ear_clip_2d([tuple(p) for p in scr[:, :2]])
        if tr is None:
            return None
        P, T = scr[:, :2], np.array(tr)
    else:
        P, T = res
    ni = len(P) - nb
    own = np.arange(len(T))
    # membrane over the obstacle: interior depth = max(requirement, mean of neighbours) (projected
    # Jacobi on the cap graph), boundary depths fixed; requirement per vertex = the deepest need in
    # the 3x3 pixels around it. Smooth (no per-pixel spikes) and as shallow as hiding allows.
    from scipy.sparse import coo_matrix
    rows = np.concatenate([T[:, k] for k in (0, 1, 2, 1, 2, 0)])
    cols = np.concatenate([T[:, k] for k in (1, 2, 0, 0, 1, 2)])
    Adj = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(P), len(P))).tocsr()
    Adj.data[:] = 1.0
    deg = np.asarray(Adj.sum(1)).ravel()
    px = np.clip(np.floor(P[:, 0]).astype(int), 0, W - 1)
    py = np.clip(np.floor(P[:, 1]).astype(int), 0, H - 1)
    req = nd3[py, px]
    req[:nb] = -np.inf
    dep = np.r_[scr[:, 2], np.full(ni, scr[:, 2].mean())]
    bad_b = set()

    def solve(dep):
        for _ in range(1500):
            avg = (Adj @ dep) / np.maximum(deg, 1)
            new = np.maximum(req, avg)
            new[:nb] = scr[:, 2]
            if np.abs(new - dep).max() < 1e-3:
                return new
            dep = new
        return dep
    base = None
    for it in range(25):
        dep = solve(dep)
        if base is None:
            base = dep.copy()
        fid, d, _ = rasterize(np.c_[P, dep], T, own, shape=(H, W))
        viol = (fid >= 0) & np.isfinite(need_depth) & (d < need_depth)
        if not viol.any():
            break
        lifted = False
        for y, x in zip(*np.nonzero(viol)):
            t = fid[y, x]
            inner = [v for v in T[t] if v >= nb]
            if not inner:
                bad_b.update(int(poly[v]) for v in T[t])
                continue
            g = need_depth[y, x] - d[y, x] + 0.1
            if any(v < nb for v in T[t]) and max(dep[v] + g - base[v] for v in inner) > MAX_EXTRA_LIFT:
                # a boundary vertex in front of the stone keeps this triangle visible: grow the hole
                bad_b.update(int(poly[v]) for v in T[t] if v < nb)
                continue
            for v in inner:
                req[v] = max(req[v], dep[v] + g)
            lifted = True
        if not lifted:
            break
    fid, d, _ = rasterize(np.c_[P, dep], T, own, shape=(H, W))
    viol = (fid >= 0) & np.isfinite(need_depth) & (d < need_depth)
    for y, x in zip(*np.nonzero(viol)):
        bad_b.update(int(poly[v]) for v in T[fid[y, x]] if v < nb)
    newV = unproject(P[nb:, 0], P[nb:, 1], dep[nb:]) if ni else np.zeros((0, 3))
    ids = np.r_[np.array(poly), len(V) + np.arange(ni)]
    faces = [ids[t] for t in T]
    return V, newV, faces, sorted(bad_b), int(viol.sum()), rim_recession


def rim_falloff(V, Vpre, F, loops, pre, factors=RIM_FALLOFF):
    """The kept mass vertices one and two edges away from a receded hole rim recede along their own
    view rays by a fraction of the neighbouring rim recession (deeper only: footprints unchanged,
    nothing comes in front of the stone), so the rim does not end in a sharp shard."""
    d0 = project(Vpre)[:, 2]
    rec = np.maximum(project(V)[:, 2] - d0, 0.0)
    fixed = {v for lp in loops for v in lp} | {v for e in pre for v in e}
    nbr = {}
    for f in F:
        for k in range(3):
            nbr.setdefault(int(f[k]), set()).update((int(f[(k + 1) % 3]), int(f[(k + 2) % 3])))
    front = {v for lp in loops for v in lp}
    seen = set(front)
    V = V.copy()
    for fac in factors:
        nxt = {}
        for v in front:
            for u in nbr.get(v, ()):
                if u in seen or u in fixed:
                    continue
                nxt[u] = max(nxt.get(u, 0.0), rec[v])
        for u, r in nxt.items():
            sx, sy, dd = project(V[u])
            q = unproject(np.array([sx]), np.array([sy]), np.array([dd + fac * r]))[0]
            if q[2] >= 0.0:
                V[u] = q
                rec[u] = fac * r
        seen |= set(nxt)
        front = set(nxt)
    return V


def first_hit_violations(mesh, need):
    bt, bo = v1.mesh_tris(mesh)
    f_id, bdep, _ = rasterize(project(mesh['V']), bt, bo)
    bad = (f_id >= 0) & np.isfinite(need) & (bdep < need)
    return f_id, bad


def drop_and_cap(top, ex_depth, assigned, bank_depth, rounds=12):
    """DROP faces first hit on 053's assigned exact stone, then close every resulting hole with a
    hidden cap behind the approved bank surfaces; holes grow where a cap cannot be hidden."""
    need_exact = np.where(assigned & np.isfinite(ex_depth), ex_depth + 0.5, np.inf)
    need_cap = need_exact + (CAP_MARGIN - 0.5)
    rep = {'drop_iterations': 0, 'faces_dropped_over_053_stone': 0, 'hole_growth_faces': 0, 'caps': []}
    F = list(top['F'])
    V = top['V']
    # open edges before the drop (collar rims, outline): holes are only cycles with other edges
    pre = {(min(a, b), max(a, b)) for cy in ops.boundary_cycles(F, V) for a, b in cy}
    for it in range(rounds):
        m = {'V': V, 'F': F}
        fid, bad = first_hit_violations(m, need_exact)
        kill = set(int(f) for f in np.unique(fid[bad]))
        if not kill:
            break
        rep['faces_dropped_over_053_stone'] += len(kill)
        F = [f for i, f in enumerate(F) if i not in kill]
        rep['drop_iterations'] = it + 1
    F = largest_piece(F, len(V))
    surf_n = None
    for rnd in range(rounds):
        cyc = ops.boundary_cycles(F, V)
        areas = [v4.poly_area(V[[a for a, b in cy]][:, :2]) for cy in cyc]
        outer = int(np.argmax(areas))
        holes = [cy for k, cy in enumerate(cyc) if k != outer and V[[a for a, b in cy], 2].max() > 0.05
                 and any((min(a, b), max(a, b)) not in pre for a, b in cy)]
        loops = []
        for cy in holes:
            V, F, loop = densify_hole(V, F, [a for a, b in cy])
            loops.append(loop)
        Vpre = V.copy()
        caps, grow, newV = [], set(), [V]
        nv = len(V)
        info = []
        for loop in loops:
            res = hidden_cap(V, loop, need_cap)
            if res is None:
                info.append({'cycle_vertices': len(loop), 'status': 'ear clip failed'})
                grow.update(loop)
                continue
            V, cv, cf, badb, nviol, rimr = res
            newV[0] = V
            off = nv - len(V)
            cf = [np.where(f >= len(V), f + off, f) for f in cf]
            newV.append(cv)
            nv += len(cv)
            caps += cf
            grow.update(badb)
            info.append({'cycle_vertices': len(loop), 'cap_faces': len(cf), 'cap_interior_vertices': len(cv),
                         'unhidden_pixels_before_growth': nviol,
                         'rim_view_ray_recession_max': rimr})
        if not grow:
            V = newV[0] = rim_falloff(V, Vpre, F, loops, pre)
            V = np.vstack(newV)
            rep['caps'] = info
            surf_n = len(F)
            F = F + caps
            break
        kill = [i for i, f in enumerate(F) if any(int(v) in grow for v in f)]
        rep['hole_growth_faces'] += len(kill)
        ks = set(kill)
        F = [f for i, f in enumerate(F) if i not in ks]
        F = largest_piece(F, len(V))
    else:
        raise RuntimeError('hidden cap did not converge')
    rep['hole_rounds'] = rnd + 1
    return {'V': V, 'F': F}, surf_n, rep


def to_mesh(V, F, nsmooth):
    from bank_geometry_lib_oct21 import S as _S  # noqa: F401 (documented axis convention)
    return {'V': V, 'F': [np.asarray(f, np.int64) for f in F], 'UV': [np.zeros((3, 2)) for _ in F],
            'MAT': np.full(len(F), v5.PROVISIONAL), 'ORIG': np.full(len(F), v1.CLOSURE),
            'SMOOTH': np.array([i < nsmooth for i in range(len(F))], bool)}


def revise(n, i, Bw, ctx, prm):
    neigh = ctx['neigh']
    cuts = [boulder_cut(neigh, k) for k in CUTS.get(n, ())]
    clouds = {k: c for k, c in ctx['cloud_of'].items() if k not in CUTS.get(n, ())}
    prm = dict(prm, noise_amp=min(prm['noise_amp'], NOISE_ABS / max(float(Bw[:, 2].max()), 1e-6)))
    keep = None
    if n in DROP:
        from scipy.ndimage import binary_dilation
        keep = binary_dilation(ctx['assigned'], iterations=4)
    top, rep = build_top(Bw, prm, ctx['hide'][n], ctx['tree'], 90 + i, clouds, cuts, keep)
    rep['flank_noise_amp'] = prm['noise_amp']
    caps = None
    if n in DROP:
        top, nsurf, caps = drop_and_cap(top, ctx['ex_depth'], ctx['assigned'], ctx['bank_depth'])
    else:
        nsurf = len(top['F'])
    V, wallF = walls_to_ground(top['V'], top['F'])
    F = list(top['F']) + wallF
    capped = 0
    for _ in range(3):  # ground cycles left by pinch vertices appear only after the first caps
        capF, c_, open_left = cap_ground(V, F)
        F = F + capF
        capped += c_
        if not capF:
            break
    mesh = to_mesh(V, F, nsurf)
    mesh, _ = ops.compact(mesh)
    rep.update({'skirt_faces': len(wallF), 'ground_caps_added': capped, 'open_cycles_above_ground': open_left,
                'open_boundary_cycles': len(ops.boundary_cycles(mesh['F'], mesh['V']))})
    if caps is not None:
        rep['drop_and_hidden_cap'] = caps
    return mesh, rep


def exactness(mesh, ex_depth, assigned):
    need = np.where(assigned & np.isfinite(ex_depth), ex_depth + 0.5, np.inf)
    _, bad = first_hit_violations(mesh, need)
    return int(bad.sum())


def context(rev):
    rhp = json.loads(RHP.read_text())
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    cloud_of = {k: v2.dense_cloud(t) for k, t in neigh.items()}
    tree = cKDTree(np.concatenate(list(cloud_of.values())))
    banks = {}
    for n in BANKS:
        z = np.load(rev / 'stage-v6' / (n.replace(' ', '-') + '.npz'), allow_pickle=True)
        banks[n] = {'V': z['V'], 'F': [np.asarray(f, np.int64) for f in z['F']], 'MAT': z['MAT'], 'ORIG': z['ORIG']}
    ex_depth = v2.assigned_exact_depth([banks[b] for b in BANKS], assigned)
    bank_depth = v1.depth_map([banks[b] for b in BANKS], [])
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {}
    for i, n in enumerate(CONTEXT):
        Bw, _ = v4.descriptor_Bw(pts[n], v5.HF)
        first[n] = v4.hf_mass(Bw, v5.HF, None, tree, 90 + i)[0]
        first[n].pop('SMOOTH')
    hide = {}
    for n in CONTEXT:
        occ = [banks[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide[n] = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
    return {'assigned': assigned, 'neigh': neigh, 'cloud_of': cloud_of, 'tree': tree, 'ex_depth': ex_depth,
            'bank_depth': bank_depth, 'pts': pts, 'hide': hide}


def run_group(n, ctx):
    i = CONTEXT.index(n)
    Bw, moved = v4.descriptor_Bw(ctx['pts'][n], v5.HF)
    keys = list(ctx['neigh'])
    hist, best = [], None
    # pit removal first; without it as a fallback (on 094 the pit samples border the DROP hole, and
    # removing them can open the hole into the outline, where no closed cap loop exists)
    for pits, clr, ang in [(p_, c_, a_) for p_ in (True, False) for c_, a_ in ((-1.0, 16), (-1.5, 16), (-0.5, 20))]:
        prm = dict(v5.HF, clearance=clr, collar_angles=ang, drop_pits=pits)
        mesh, rep = revise(n, i, Bw, ctx, prm)
        dep = v8.depth_report(mesh, ctx['neigh'], keys)
        worst = max([d['max_depth_game_units'] for d in dep.values()] + [0.0])
        viol = exactness(mesh, ctx['ex_depth'], ctx['assigned'])
        h = {'flank_pit_removal': pits, 'collar_clearance': clr, 'collar_angles': ang, 'worst_depth_game_units': worst, 'exact_stone_first_hit_violations': viol,
             'open_boundary_cycles': rep['open_boundary_cycles']}
        hist.append(h)
        score = (viol > 0, worst > LIMIT, rep['open_boundary_cycles'], not pits, worst)
        if best is None or score < best[0]:
            best = (score, mesh, rep, dep, h)
    _, mesh, rep, dep, h = best
    worst = h['worst_depth_game_units']
    rep.update({'attempts': hist, 'chosen': h, 'penetration_depth_game_units': dep, 'worst_penetration_game_units': worst,
                'within_2_game_units': worst <= LIMIT, 'exact_stone_first_hit_violations': h['exact_stone_first_hit_violations'],
                'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n], 'descriptor_footprint_changed': False, 'gameplay_files_modified': False,
                'out_of_map_vertices': moved, 'decision': DECISION[n],
                'material': 'provisional neutral stone (appearance pending, separate scope)'})
    return mesh, rep


def save(stage, n, m):
    key = n.replace(' ', '-').replace('.001', '')
    np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                        MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=m['SMOOTH'])


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    ctx = context(rev)
    out, reports = {}, {}
    for n in REVISED:
        out[n], reports[n] = run_group(n, ctx)
    stage.mkdir(parents=True)
    for n in BANKS:
        key = n.replace(' ', '-')
        shutil.copyfile(rev / 'stage-v6' / f'{key}.npz', stage / f'{key}.npz')
        reports[n] = {'source': 'stage-v6 (user-approved geometry, file copied unchanged)'}
    shutil.copyfile(rev / 'stage-v8' / 'building-097.npz', stage / 'building-097.npz')
    r8 = json.loads((rev / 'stage-v8/revision-report.json').read_text())['groups']['building-097.001']
    reports['building-097.001'] = dict(r8, source='stage-v8 (user-approved in gallery-v8, file copied unchanged)')
    for n in REVISED:
        save(stage, n, out[n])
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v9', 'decision': 'gallery-v8/user-approval-oct23-v1.json (all as recommended; held_card_decisions)',
                                                            'groups': {n: reports[n] for n in ALL}}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: reports[n].get(k) for k in ('chosen', 'boulder_cuts', 'max_mesh_top_lowering_by_envelope_game_units',
                                                           'drop_and_hidden_cap', 'ground_caps_added', 'open_cycles_above_ground')}
                      for n in REVISED}, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

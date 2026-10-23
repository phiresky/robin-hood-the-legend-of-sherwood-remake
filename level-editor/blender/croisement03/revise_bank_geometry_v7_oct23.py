"""Seventh round (v7) for the context masses 094-097 under user-approval-oct23-v2.json: neighbour
contact is measured by interpenetration depth (at most 2 game units) instead of triangle pairs.

Usage: python3 revise_bank_geometry_v7_oct23.py <revision dir> <stage dir (must not exist)>

052/053/054 are the approved v6 meshes (copied unchanged). 094-097: v5 neighbour-wrapping
heightfield whose collar rings sit INSIDE each neighbour column (negative clearance), so the rim
and the tube wall are hidden in the trunk/boulder (no slots, no pits) and the penetration stays
shallow; exact top heights kept (mesh-only trim where the decision allows); faces over assigned
stone recede. Penetration depth is measured in GAME units (x, -y*S, z*C) both ways: mass surface
samples inside a neighbour (nearest-triangle side test) and neighbour samples inside the closed mass.
"""
import sys, json
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v4_oct22 as v4
import revise_bank_geometry_v5_oct23 as v5

ALL, BANKS, CONTEXT = v1.ALL, v1.BANKS, v1.CONTEXT
LIMIT = 2.0
G = np.array([1.0, S, C])  # Blender -> game axis scale (sign irrelevant for distances)


def closest_on_tris(P, T):
    """Closest points on triangles T (m,3,3) for points P (m,3) (pairwise)."""
    a, b, c = T[:, 0], T[:, 1], T[:, 2]
    ab, ac, ap = b - a, c - a, P - a
    d1, d2 = np.einsum('ij,ij->i', ab, ap), np.einsum('ij,ij->i', ac, ap)
    bp = P - b
    d3, d4 = np.einsum('ij,ij->i', ab, bp), np.einsum('ij,ij->i', ac, bp)
    cp = P - c
    d5, d6 = np.einsum('ij,ij->i', ab, cp), np.einsum('ij,ij->i', ac, cp)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    denom = np.where(np.abs(va + vb + vc) < 1e-12, 1e-12, va + vb + vc)
    v = vb / denom
    w = vc / denom
    res = a + ab * v[:, None] + ac * w[:, None]
    # region fallbacks
    m = (d1 <= 0) & (d2 <= 0); res[m] = a[m]
    m = (d3 >= 0) & (d4 <= d3); res[m] = b[m]
    m = (d6 >= 0) & (d5 <= d6); res[m] = c[m]
    m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)
    t = d1 / np.where(np.abs(d1 - d3) < 1e-12, 1e-12, d1 - d3); res[m] = (a + ab * t[:, None])[m]
    m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)
    t = d2 / np.where(np.abs(d2 - d6) < 1e-12, 1e-12, d2 - d6); res[m] = (a + ac * t[:, None])[m]
    m = (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)
    t = (d4 - d3) / np.where(np.abs((d4 - d3) + (d5 - d6)) < 1e-12, 1e-12, (d4 - d3) + (d5 - d6))
    res[m] = (b + (c - b) * t[:, None])[m]
    return res


def penetration(points, tris, k=8):
    """Max depth (game units) of points that lie behind the nearest oriented triangle of `tris`."""
    if not len(points) or not len(tris):
        return 0.0, 0
    Tg = tris * G
    Pg = points * G
    cen = Tg.mean(1)
    tree = cKDTree(cen)
    kk = min(k, len(cen))
    _, idx = tree.query(Pg, k=kk)
    idx = idx.reshape(len(Pg), -1)
    best_d = np.full(len(Pg), np.inf)
    best_s = np.zeros(len(Pg))
    for j in range(idx.shape[1]):
        T = Tg[idx[:, j]]
        q = closest_on_tris(Pg, T)
        d = np.linalg.norm(Pg - q, axis=1)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        s = np.einsum('ij,ij->i', Pg - q, n)
        better = d < best_d
        best_d[better] = d[better]
        best_s[better] = s[better]
    inside = best_s < 0
    return (float(best_d[inside].max()) if inside.any() else 0.0), int(inside.sum())


def surface_samples(mesh):
    T, _ = v1.mesh_tris(mesh)
    V = mesh['V']
    return np.vstack([V, V[T].mean(1)])


def hull_depths(points, hull_pts):
    """Depth (game units) of points inside the convex hull of hull_pts (distance to the nearest facet)."""
    from scipy.spatial import ConvexHull
    try:
        h = ConvexHull(hull_pts)
    except Exception:
        return np.zeros(len(points)), np.zeros(len(points), bool)
    eq = h.equations  # n . x + d <= 0 inside
    sd = points @ eq[:, :3].T + eq[:, 3]
    inside = (sd < -1e-9).all(1)
    return np.where(inside, -sd.max(1), 0.0), inside


def inside_mass(points, tris):
    """Parity of +z ray crossings with the closed mass (heightfield masses are z-monotone shells)."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    lo, hi = tris[:, :, :2].min(1), tris[:, :, :2].max(1)
    out = np.zeros(len(points), bool)
    for i, p in enumerate(points):
        cand = np.nonzero((lo[:, 0] <= p[0]) & (hi[:, 0] >= p[0]) & (lo[:, 1] <= p[1]) & (hi[:, 1] >= p[1]))[0]
        if not len(cand):
            continue
        A, B, Cc = a[cand], b[cand], c[cand]
        d = (B[:, 0] - A[:, 0]) * (Cc[:, 1] - A[:, 1]) - (B[:, 1] - A[:, 1]) * (Cc[:, 0] - A[:, 0])
        ok = np.abs(d) > 1e-12
        u = ((B[:, 0] - p[0]) * (Cc[:, 1] - p[1]) - (B[:, 1] - p[1]) * (Cc[:, 0] - p[0])) / np.where(ok, d, 1)
        v = ((Cc[:, 0] - p[0]) * (A[:, 1] - p[1]) - (Cc[:, 1] - p[1]) * (A[:, 0] - p[0])) / np.where(ok, d, 1)
        w = 1 - u - v
        hit = ok & (u >= 0) & (v >= 0) & (w >= 0)
        z = u * A[:, 2] + v * B[:, 2] + w * Cc[:, 2]
        out[i] = (hit & (z > p[2])).sum() % 2 == 1
    return out


def push_out_of_hulls(mesh, neigh, keys, eps=0.3, rounds=3):
    """Move mass vertices that lie inside a neighbour's convex hull onto the hull (nearest facet,
    + eps game units), so the mass meets the trunk/boulder in contact instead of passing through."""
    from scipy.spatial import ConvexHull
    V = mesh['V']
    lo, hi = V.min(0) - 2, V.max(0) + 2
    moved = 0
    for _ in range(rounds):
        for k in keys:
            nt = neigh[k].reshape(-1, 3)
            if not ((nt >= lo).all(1) & (nt <= hi).all(1)).any():
                continue
            hp = nt * G
            try:
                h = ConvexHull(hp)
            except Exception:
                continue
            eq = h.equations
            P = V * G
            box = (P >= hp.min(0) - 1).all(1) & (P <= hp.max(0) + 1).all(1)
            idx = np.nonzero(box)[0]
            if not len(idx):
                continue
            sd = P[idx] @ eq[:, :3].T + eq[:, 3]
            ins = (sd < 0).all(1)
            if not ins.any():
                continue
            ii = idx[ins]
            f = sd[ins].argmax(1)
            dist = -sd[ins, f] + eps
            Pn = P[ii] + eq[f, :3] * dist[:, None]
            V[ii] = Pn / G
            moved += len(ii)
    mesh['V'] = V
    return moved


def depth_report(mesh, neigh, keys):
    """Interpenetration depth in GAME units, robust to open neighbour meshes: neighbour pieces are
    taken as their convex hulls (trunk segments, boulders); the mass is a closed z-monotone shell."""
    T, _ = v1.mesh_tris(mesh)
    mt = mesh['V'][T]
    lo, hi = mt.reshape(-1, 3).min(0) - 2, mt.reshape(-1, 3).max(0) + 2
    samples = surface_samples(mesh)
    stree = cKDTree(samples * G)
    out = {}
    for k in keys:
        nt = neigh[k]
        ns = np.vstack([nt.reshape(-1, 3), nt.mean(1)])
        near = (ns >= lo).all(1) & (ns <= hi).all(1)
        if near.sum() < 4:
            continue
        hullp = nt.reshape(-1, 3) * G
        cand = samples[(samples >= hullp.min(0) / G - 1).all(1) & (samples <= hullp.max(0) / G + 1).all(1)]
        d1 = 0.0
        if len(cand):
            dd, ins = hull_depths(cand * G, hullp)
            d1 = float(dd.max()) if ins.any() else 0.0
        pts = ns[near]
        insm = inside_mass(pts, mt)
        d2 = float(stree.query(pts[insm] * G)[0].max()) if insm.any() else 0.0
        if d1 > 0 or d2 > 0:
            out[k] = {'mass_in_neighbour_hull_max': d1, 'neighbour_in_mass_max': d2, 'neighbour_samples_inside_mass': int(insm.sum()),
                      'max_depth_game_units': max(d1, d2)}
    return out


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    import revise_bank_geometry_v6_oct23 as v6
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    base = {n: ops.from_worker(load_base(rev, n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    cloud_of = {k: v2.dense_cloud(t) for k, t in neigh.items()}
    tree = cKDTree(np.concatenate(list(cloud_of.values())))
    ntris = np.concatenate(list(neigh.values()))
    new, reports, smooth = {}, {}, {}
    for n in BANKS:
        z = np.load(rev / 'stage-v6' / (n.replace(' ', '-') + '.npz'), allow_pickle=True)
        new[n] = {'V': z['V'], 'F': [np.asarray(f, np.int64) for f in z['F']], 'UV': [np.asarray(u, float) for u in z['UV']],
                  'MAT': z['MAT'], 'ORIG': z['ORIG']}
        smooth[n] = z['SMOOTH']
        reports[n] = {'source': 'stage-v6 (user-approved geometry, unchanged)'}
    ex_depth = v2.assigned_exact_depth([new[b] for b in BANKS], assigned)
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {}
    for i, n in enumerate(CONTEXT):
        Bw, _ = v4.descriptor_Bw(pts[n], v5.HF)
        first[n] = v4.hf_mass(Bw, v5.HF, None, tree, 90 + i)[0]
        first[n].pop('SMOOTH')
    keys = list(neigh)
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        Bw, moved = v4.descriptor_Bw(pts[n], v5.HF)
        hist, best = [], None
        for clr, ang in ((-1.0, 16), (-1.5, 16), (-0.5, 20)):
            prm = dict(v5.HF, clearance=clr, collar_angles=ang)
            mesh, rep = v5.wrap_mass(Bw, prm, hide, tree, 90 + i, cloud_of, ntris)
            rec = v5.push_behind(mesh, ex_depth, assigned)
            top0 = mesh['V'][:, 2].copy()
            pushed = push_out_of_hulls(mesh, neigh, keys)
            rec2 = v5.push_behind(mesh, ex_depth, assigned)
            rep['vertices_pushed_out_of_neighbour_hulls'] = pushed
            rep['max_height_change_by_hull_push_game_units'] = float(np.abs(mesh['V'][:, 2] - top0).max() * C)
            dep = depth_report(mesh, neigh, keys)
            worst = max([d['max_depth_game_units'] for d in dep.values()] + [0.0])
            hist.append({'collar_clearance': clr, 'collar_angles': ang, 'worst_depth_game_units': worst})
            if best is None or worst < best[0]:
                best = (worst, mesh, rep, rec, dep, clr)
            if worst <= LIMIT:
                break
        worst, mesh, rep, rec, dep, clr = best
        rep.update({'attempts': hist, 'face_recession_iterations': rec, 'penetration_depth_game_units': dep,
                    'worst_penetration_game_units': worst, 'within_2_game_units': worst <= LIMIT, 'collar_clearance': clr,
                    'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n], 'descriptor_footprint_changed': False, 'out_of_map_vertices': moved,
                    'material': 'provisional neutral stone (appearance pending, separate scope)'})
        smooth[n] = mesh.pop('SMOOTH')
        new[n], reports[n] = mesh, rep
    # approved-worker reference depths (for the record)
    for n in CONTEXT:
        reports[n]['approved_worker_penetration_game_units'] = {k: d['max_depth_game_units'] for k, d in depth_report(base[n], neigh, keys).items()}
    stage.mkdir(parents=True)
    for n in ALL:
        m = new[n]
        if n in CONTEXT:
            m, _ = ops.compact(m)
        key = n.replace(' ', '-').replace('.001', '')
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=smooth[n])
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v7', 'decision': 'gallery-v6/user-approval-oct23-v2.json (PENETRATION_DEPTH <= 2 game units)',
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: reports[n].get(k) for k in ('worst_penetration_game_units', 'within_2_game_units', 'collar_clearance',
                                                           'approved_worker_penetration_game_units')} for n in CONTEXT}, indent=1, default=float))


def load_base(rev, n):
    return v1.load(rev / 'extract/baseline-geometry.npz', n)


if __name__ == '__main__':
    main(*sys.argv[1:3])

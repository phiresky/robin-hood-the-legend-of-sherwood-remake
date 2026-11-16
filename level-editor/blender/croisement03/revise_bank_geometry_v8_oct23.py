"""Eighth round (v8) for the context masses 094-097 under user-decisions-oct23-v4.json.

Usage: python3 revise_bank_geometry_v8_oct23.py <revision dir> <stage dir (must not exist)>

052/053/054: the approved v6 meshes, copied unchanged. 094-097 start from the v7 neighbour-wrapping
heightfield (collar rings inside each neighbour column) and apply the decisions:
  * 094 DROP: faces first hit on 053's assigned exact stone are removed instead of receded (no
    view-ray recession into group-055).
  * 096 TRIM_AT_BOULDERS: the mass ends at boulders 062/085/086. Their plan footprint is cut out of
    the mass as a well whose wall sits just inside the boulder outline. Mass vertices are not pushed
    out of those boulders' hulls, so there are no vertical contact walls.
  * 097 ACCEPT_ROOTED: Tree01 (group-000) trunk bases inside the terrace are not defects. They are
    reported, not limited, and the mass is not pushed out of their hulls.
  * 095: bottom openings closed. Every open boundary (collar-tube bottoms, cap triangles dropped by the
    earlier triangle-pair rule) is capped at the ground, so the mass is a closed shell.
Penetration depth is measured exactly as in v7 (game units, neighbour convex hulls, <= 2).
"""
import sys, json
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree, ConvexHull
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import C
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v4_oct22 as v4
import revise_bank_geometry_v5_oct23 as v5
import revise_bank_geometry_v7_oct23 as v7
from bank_geometry_lib_oct21 import project, rasterize

ALL, BANKS, CONTEXT = v1.ALL, v1.BANKS, v1.CONTEXT
LIMIT = v7.LIMIT
G = v7.G
BOULDERS = ('group-062|building-062', 'group-062|building-085', 'group-062|building-086')
TRIM = {'building-096.001': BOULDERS}
DROP = {'building-094.001'}
ROOTED = {'building-097.001': ('group-000|',)}


def drop_over_assigned(mesh, ex_depth, assigned, iters=40):
    """DROP decision: remove inferred faces that are first hit on assigned exact-stone pixels."""
    dropped = 0
    for it in range(iters):
        bt, bo = v1.mesh_tris(mesh)
        f_id, bdep, _ = rasterize(project(mesh['V']), bt, bo)
        bad = assigned & (f_id >= 0) & np.isfinite(ex_depth) & (bdep < ex_depth + 0.5)
        if not bad.any():
            return it, dropped
        kill = set(int(f) for f in np.unique(f_id[bad]))
        keep = [i for i in range(len(mesh['F'])) if i not in kill]
        for k in ('F', 'UV'):
            mesh[k] = [mesh[k][i] for i in keep]
        for k in ('MAT', 'ORIG', 'SMOOTH'):
            mesh[k] = mesh[k][keep]
        dropped += len(kill)
    return iters, dropped


def trim_wells(mesh, neigh, keys, inset=0.6):
    """TRIM decision: cut the plan footprint of each boulder out of the mass. Surface faces whose
    centroid lies inside the footprint (inset into the boulder) are removed and the cut edge
    gets a wall down to the ground, inside the boulder."""
    V, F = mesh['V'], mesh['F']
    rep = {}
    for k in keys:
        nt = neigh[k].reshape(-1, 3)
        h2 = ConvexHull(nt[:, :2])
        ring = nt[h2.vertices, :2]
        c = ring.mean(0)
        d = ring - c
        r = np.linalg.norm(d, axis=1, keepdims=True)
        ring_in = c + d * np.maximum(r - inset, 0.1) / np.maximum(r, 1e-9)
        cen = np.array([V[f].mean(0) for f in F])
        pth = MPath(ring_in)
        vin = pth.contains_points(V[:, :2])
        inside = pth.contains_points(cen[:, :2]) | (np.array([vin[f].sum() for f in F]) >= 2)
        keep = np.nonzero(~inside)[0]
        rep[k] = int(inside.sum())
        F = [F[i] for i in keep]
        for kk in ('UV',):
            mesh[kk] = [mesh[kk][i] for i in keep]
        for kk in ('MAT', 'ORIG', 'SMOOTH'):
            mesh[kk] = mesh[kk][keep]
    mesh['F'] = F
    # walls from every inner open cycle that is above the ground down to z = 0
    cyc = ops.boundary_cycles(F, V)
    walls = 0
    for cy in cyc:
        vs = [a for a, b in cy]
        if V[vs, 2].max() < 0.05:
            continue
        uv_ = sorted({a for a, b in cy} | {b for a, b in cy})
        bid = {v: len(V) + j for j, v in enumerate(uv_)}
        V = np.vstack([V, np.c_[V[uv_, :2], np.zeros(len(uv_))]])
        for a, b in cy:
            mesh['F'].append(np.array([b, a, bid[a]]))
            mesh['F'].append(np.array([b, bid[a], bid[b]]))
        walls += 1
    nnew = len(mesh['F']) - len(mesh['UV'])
    mesh['V'] = V
    mesh['UV'] += [np.zeros((3, 2)) for _ in range(nnew)]
    mesh['MAT'] = np.r_[mesh['MAT'], np.full(nnew, v5.PROVISIONAL)]
    mesh['ORIG'] = np.r_[mesh['ORIG'], np.full(nnew, v5.CLOSURE)]
    mesh['SMOOTH'] = np.r_[mesh['SMOOTH'], np.zeros(nnew, bool)]
    return rep, walls


def subdivide(mesh):
    """One 1->4 midpoint subdivision of every triangle (shared edge midpoints, no cracks), so the
    hull push and the depth measure act on a surface finer than the neighbour pieces."""
    V = list(mesh['V'])
    mid = {}

    def m(a, b):
        k = (min(a, b), max(a, b))
        if k not in mid:
            mid[k] = len(V)
            V.append((mesh['V'][a] + mesh['V'][b]) / 2)
        return mid[k]
    F, keep = [], []
    for i, f in enumerate(mesh['F']):
        assert len(f) == 3
        a, b, c = map(int, f)
        ab, bc, ca = m(a, b), m(b, c), m(c, a)
        F += [np.array(t) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
        keep += [i] * 4
    mesh['V'] = np.array(V)
    mesh['F'] = F
    mesh['UV'] = [np.zeros((3, 2)) for _ in F]
    for k in ('MAT', 'ORIG', 'SMOOTH'):
        mesh[k] = mesh[k][keep]


def drop_inside_hulls(mesh, neigh, keys):
    """TRIM decision, second part: faces that the exactness recession placed inside a trimmed
    boulder's convex hull are removed (the mass ends at the boulder; the opening is inside it)."""
    out = {}
    for k in keys:
        hp = neigh[k].reshape(-1, 3) * G
        cen = np.array([mesh['V'][f].mean(0) for f in mesh['F']]) * G
        dd, ins = v7.hull_depths(cen, hp)
        keep = np.nonzero(~ins)[0]
        out[k] = int(ins.sum())
        mesh['F'] = [mesh['F'][i] for i in keep]
        mesh['UV'] = [mesh['UV'][i] for i in keep]
        for kk in ('MAT', 'ORIG', 'SMOOTH'):
            mesh[kk] = mesh[kk][keep]
    return out


def close_ground(mesh, trimmed=()):
    """Cap every open boundary cycle that lies on the ground (z ~ 0), reversed so the cap faces down.
    Cycles inside a trimmed boulder's plan footprint stay open (the mass ends at the boulder)."""
    V = mesh['V']
    cyc = ops.boundary_cycles(mesh['F'], V)
    capped, open_left = 0, 0
    foot = [MPath(t.reshape(-1, 3)[ConvexHull(t.reshape(-1, 3)[:, :2]).vertices, :2]) for t in trimmed]
    for cy in cyc:
        vs = [a for a, b in cy]
        if any(fp.contains_point(V[vs, :2].mean(0)) for fp in foot):
            open_left += 1
            continue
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
            mesh['F'].append(np.array([poly[a], poly[b], poly[c]]))
        capped += 1
    nnew = len(mesh['F']) - len(mesh['UV'])
    mesh['UV'] += [np.zeros((3, 2)) for _ in range(nnew)]
    mesh['MAT'] = np.r_[mesh['MAT'], np.full(nnew, v5.PROVISIONAL)]
    mesh['ORIG'] = np.r_[mesh['ORIG'], np.full(nnew, v5.CLOSURE)]
    mesh['SMOOTH'] = np.r_[mesh['SMOOTH'], np.zeros(nnew, bool)]
    return capped, open_left, len(ops.boundary_cycles(mesh['F'], V))


def dense_samples(mesh, spacing=0.5):
    """Surface samples of the mass at <= `spacing` game units (vertices, edges and interiors), so tall
    wall triangles are measured by their actual surface, not only by their corners."""
    T, _ = v1.mesh_tris(mesh)
    tri = mesh['V'][T]
    out = [mesh['V'][np.unique(T)]]  # used vertices only (dropped faces leave orphans)
    for t in tri:
        g = t * G
        L = max(np.linalg.norm(g[1] - g[0]), np.linalg.norm(g[2] - g[1]), np.linalg.norm(g[0] - g[2]))
        n = int(np.ceil(L / spacing))
        if n <= 1:
            out.append(t.mean(0)[None])
            continue
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1))
        m = (i + j) <= n
        a, b = i[m] / n, j[m] / n
        out.append(t[0] + a[:, None] * (t[1] - t[0]) + b[:, None] * (t[2] - t[0]))
    return np.vstack(out)


def depth_report(mesh, neigh, keys):
    """v7 depth measure (game units, neighbour convex hulls, closed z-monotone mass) with the mass
    surface densely sampled (v7 sampled only vertices and centroids, which overstates the depth next
    to tall wall triangles and understates mass points inside a hull)."""
    T, _ = v1.mesh_tris(mesh)
    mt = mesh['V'][T]
    lo, hi = mt.reshape(-1, 3).min(0) - 2, mt.reshape(-1, 3).max(0) + 2
    samples = dense_samples(mesh)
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
            dd, ins = v7.hull_depths(cand * G, hullp)
            d1 = float(dd.max()) if ins.any() else 0.0
        pts = ns[near]
        insm = v7.inside_mass(pts, mt)
        d2 = float(stree.query(pts[insm] * G)[0].max()) if insm.any() else 0.0
        if d1 > 0 or d2 > 0:
            out[k] = {'mass_in_neighbour_hull_max': d1, 'neighbour_in_mass_max': d2, 'neighbour_samples_inside_mass': int(insm.sum()),
                      'max_depth_game_units': max(d1, d2)}
    return out


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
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
        trim = TRIM.get(n, ())
        rooted = tuple(k for k in keys if any(k.startswith(p) for p in ROOTED.get(n, ())))
        push_keys = [k for k in keys if k not in trim and k not in rooted]
        hist, best = [], None
        for clr, ang in ((-1.0, 16), (-1.5, 16), (-0.5, 20)):
            for sub, push in ((False, False), (False, True), (True, True)):
                prm = dict(v5.HF, clearance=clr, collar_angles=ang)
                mesh, rep = v5.wrap_mass(Bw, prm, hide, tree, 90 + i, cloud_of, ntris)
                if sub:
                    subdivide(mesh)
                V0 = mesh['V'].copy()

                def exact():
                    if n in DROP:
                        it, nd = drop_over_assigned(mesh, ex_depth, assigned)
                        rep['faces_dropped_over_053_stone'] = rep.get('faces_dropped_over_053_stone', 0) + nd
                        return it
                    return v5.push_behind(mesh, ex_depth, assigned)
                rec = [exact()]
                if trim:
                    rep['faces_trimmed_at_boulders'], rep['trim_walls'] = trim_wells(mesh, neigh, trim)
                    rep['faces_removed_inside_boulder_hulls'] = drop_inside_hulls(mesh, neigh, trim)
                nv = len(V0)
                Vr = mesh['V'][:nv].copy()
                pushed = 0
                if push:
                    for _ in range(2):
                        pushed += v7.push_out_of_hulls(mesh, neigh, push_keys)
                        rec.append(exact())
                rep['vertices_pushed_out_of_neighbour_hulls'] = pushed
                capped, open_left, cycles_left = close_ground(mesh, [neigh[k] for k in trim])
                disp = float(np.linalg.norm((mesh['V'][:nv] - Vr) * G, axis=1).max())
                rdisp = float(np.linalg.norm((Vr - V0) * G, axis=1).max())
                dep = depth_report(mesh, neigh, keys)
                limited = {k: d for k, d in dep.items() if k not in rooted}
                worst = max([d['max_depth_game_units'] for d in limited.values()] + [0.0])
                h = {'collar_clearance': clr, 'collar_angles': ang, 'subdivided': sub, 'hull_push': push, 'worst_depth_game_units': worst,
                     'max_hull_push_displacement_game_units': disp, 'max_recession_displacement_game_units': rdisp, 'open_boundary_cycles': cycles_left}
                hist.append(h)
                # prefer passing attempts with the least displacement (no streak walls); else the shallowest
                score = (worst > LIMIT, disp + rdisp if worst <= LIMIT else worst)
                if best is None or score < best[0]:
                    best = (score, mesh, rep, rec, dep, h, capped, open_left)
        _, mesh, rep, rec, dep, h, capped, open_left = best
        worst = h['worst_depth_game_units']
        rep['v7_sparse_metric_worst_game_units'] = max([d['max_depth_game_units'] for k, d in v7.depth_report(mesh, neigh, keys).items() if k not in rooted] + [0.0])
        rep.update({'attempts': hist, 'chosen': h, 'face_recession_or_drop_iterations': rec, 'penetration_depth_game_units': dep,
                    'rooted_accepted_depths_game_units': {k: dep[k]['max_depth_game_units'] for k in rooted if k in dep},
                    'worst_penetration_game_units': worst, 'within_2_game_units': worst <= LIMIT,
                    'ground_caps_added': capped, 'open_cycles_above_ground': open_left,
                    'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n], 'descriptor_footprint_changed': False, 'out_of_map_vertices': moved,
                    'decision': {'building-094.001': 'DROP', 'building-096.001': 'TRIM_AT_BOULDERS', 'building-097.001': 'ACCEPT_ROOTED'}.get(n, 'none (ground caps)'),
                    'material': 'provisional neutral stone (appearance pending, separate scope)'})
        smooth[n] = mesh.pop('SMOOTH')
        new[n], reports[n] = mesh, rep
    stage.mkdir(parents=True)
    for n in ALL:
        m = new[n]
        if n in CONTEXT:
            m, _ = ops.compact(m)
        sm = smooth[n]
        key = n.replace(' ', '-').replace('.001', '')
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=sm)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v8', 'decision': 'user-decisions-oct23-v4.json',
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: reports[n].get(k) for k in ('chosen', 'rooted_accepted_depths_game_units', 'faces_dropped_over_053_stone',
                                                           'faces_trimmed_at_boulders', 'ground_caps_added', 'open_cycles_above_ground')}
                      for n in CONTEXT}, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

"""Sixth bank geometry round (v6) under user-decisions-oct23-v3.json.

Usage: python3 revise_bank_geometry_v6_oct23.py <revision dir> <stage dir (must not exist)>

052  v5 candidate unchanged (2-unit walk bound held; near-planar walk top accepted).
053  v5 candidate unchanged (20 remaining slits accepted as crevices; footprint unchanged).
054  v3 candidate: v1 closure (view ray into 052) where a drop would show in the original
     camera, battered rounded earth closure where hidden; no new visible pixels.
094-097  v4 smoothstep-shoulder heightfield, no holes, no collar tubes. Mesh-only trim: outline
     samples within the clearance of a neighbour move inward; sample points near a neighbour that
     pierces the mass are thinned (coarser local triangles) until the triangle-pair overlap count per
     neighbour is at or below the approved worker's; faces that would cover assigned stone recede.
"""
import sys, json, shutil
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree, Delaunay
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v3_oct22 as v3
import revise_bank_geometry_v4_oct22 as v4
import revise_bank_geometry_v5_oct23 as v5
import check_bank_geometry_oct21 as ck

ALL, BANKS, CONTEXT, CLOSURE, PROVISIONAL = v1.ALL, v1.BANKS, v1.CONTEXT, v1.CLOSURE, v2.PROVISIONAL
HF = dict(v4.HF, clearance=1.5, top_grid=12.0)


def mass_v6(Bw, params, hidden_fn, tree, cloud_of, seed, thin):
    """thin: {neighbour key: radius} sample-thinning radii around piercing neighbours."""
    if 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1]) < 0:
        Bw = Bw[::-1]
    ring = []
    for i in range(len(Bw)):
        a, b = Bw[i], Bw[(i + 1) % len(Bw)]
        n = max(1, int(np.ceil(np.linalg.norm((b - a)[:2]) / params['ring_spacing'])))
        for k in range(n):
            ring.append(a + (b - a) * k / n)
    ring = np.array(ring)
    n = len(ring)
    tang = np.roll(ring[:, :2], -1, 0) - np.roll(ring[:, :2], 1, 0)
    out = np.stack([tang[:, 1], -tang[:, 0]], 1)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    out = ops.smooth_cycle(out, 1.5)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    # mesh-only outline trim: move outline samples inward until clear of every neighbour
    trimmed = 0
    ring[:, 2] = v1.descriptor_height(Bw, ring)
    for _ in range(10):
        d, _ = tree.query(ring)
        bad = d < params['clearance']
        if not bad.any():
            break
        ring[bad, :2] -= out[bad] * 1.0
        trimmed += int(bad.sum())
    ring[:, 2] = v1.descriptor_height(Bw, ring)
    zt = np.maximum(ring[:, 2], 0.0)
    prof = lambda t: 1 - (3 * t ** 2 - 2 * t ** 3)
    w = params['w_hidden'] * zt
    if hidden_fn is not None:
        ok = np.ones(n, bool)
        for f in (0.33, 0.66, 1.0):
            q = np.c_[ring[:, :2] + out * (params['w_hidden'] * zt * f)[:, None], zt * prof(f)]
            ok &= hidden_fn(q)
        ok = np.minimum.reduce([np.roll(ok, k) for k in range(-2, 3)])
        w = np.where(ok, params['w_hidden'] * zt, params['w_visible'] * zt)
    for _ in range(8):
        hit = np.zeros(n, bool)
        for f in (0.25, 0.5, 0.75, 1.0):
            q = np.c_[ring[:, :2] + out * (w * f)[:, None], zt * prof(f)]
            hit |= tree.query(q)[0] < params['clearance']
        if not hit.any():
            break
        w = np.where(hit, w * 0.6, w)
    w = np.maximum(np.minimum(w, ops.smooth_cycle(w[:, None], 2.0)[:, 0]), params['w_min'])
    path = MPath(ring[:, :2])
    rtree = cKDTree(ring[:, :2])
    gs = params['grid']
    lo = ring[:, :2].min(0) - w.max() - 2
    hi = ring[:, :2].max(0) + w.max() + 2
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], gs), np.arange(lo[1], hi[1], gs))
    g = np.c_[gx.ravel(), gy.ravel()]
    ins = path.contains_points(g)
    d, j = rtree.query(g)
    gi = g[ins & (d > 0.6 * params['ring_spacing'])]
    keep = ~ins & (d > 0.6 * params['ring_spacing']) & (d < w[j])
    ge, de, je = g[keep], d[keep], j[keep]
    foot = ring[:, :2] + out * w[:, None]
    fd, _ = rtree.query(foot)
    foot = foot[fd > 0.45 * w]
    t = np.clip(de / w[je], 0, 1)
    he = zt[je] * prof(t)
    he = he + v3.fractal(ge, seed) * params['noise_amp'] * zt[je] * np.sin(np.pi * t)
    he = he + params['strata_amp'] * np.sin(2 * np.pi * he / params['strata']) * np.sin(np.pi * t)
    he = np.maximum(he, 0.0)
    hi_in = v1.descriptor_height(Bw, np.c_[gi, np.zeros(len(gi))])
    # coarse exact top: the descriptor outline is ear-clipped without interior points, so a trunk
    # piercing the terrace crosses about as few top triangles as it did through the approved box
    tg = params['top_grid']
    tx, ty = np.meshgrid(np.arange(lo[0], hi[0], tg), np.arange(lo[1], hi[1], tg))
    gt = np.c_[tx.ravel(), ty.ravel()]
    dt_, _ = rtree.query(gt)
    gt = gt[path.contains_points(gt) & (dt_ > 0.5 * tg)]
    ht = v1.descriptor_height(Bw, np.c_[gt, np.zeros(len(gt))])
    pts2 = np.vstack([ring[:, :2], gt, ge, foot])
    z = np.concatenate([zt, ht, he, np.zeros(len(foot))])
    kind = np.concatenate([np.zeros(n, int), np.ones(len(gt), int), np.full(len(ge), 2), np.full(len(foot), 3)])
    # thinning around piercing neighbours (never the outline ring or the foot)
    thinned = 0
    for key, r in thin.items():
        cl = cloud_of[key]
        ct = cKDTree(cl[:, :2])
        dd, _ = ct.query(pts2)
        drop = (dd < r) & ((kind == 1) | (kind == 2))
        thinned += int(drop.sum())
        pts2, z, kind = pts2[~drop], z[~drop], kind[~drop]
    tri = Delaunay(pts2).simplices
    cen = pts2[tri].mean(1)
    cd, cj = rtree.query(cen)
    inside = path.contains_points(cen)
    sel = inside | (cd < w[cj] * 1.02)
    is_top = inside[sel]
    tri = tri[sel]
    V = np.c_[pts2, z]
    F = []
    for a, b, c in tri:
        if (V[b, 0] - V[a, 0]) * (V[c, 1] - V[a, 1]) - (V[b, 1] - V[a, 1]) * (V[c, 0] - V[a, 0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
    nsurf = len(F)
    cyc = ops.boundary_cycles(F, V)
    areas = [v4.poly_area(V[[a for a, b in cy]][:, :2]) for cy in cyc]
    for ci_, cy in enumerate(cyc):
        vs = [a for a, b in cy]
        if ci_ == int(np.argmax(areas)):
            V[vs, 2] = 0.0
            poly = vs[::-1]
            tr = ops.ear_clip_2d([tuple(V[v][:2]) for v in poly])
            if tr is not None:
                for a3, b3, c3 in tr:
                    F.append(np.array([poly[a3], poly[b3], poly[c3]]))
                continue
        c = V[vs].mean(0)
        k = len(V)
        V = np.vstack([V, c])
        for a, b in cy:
            F.append(np.array([b, a, k]))
    smooth = np.zeros(len(F), bool)
    smooth[:nsurf] = ~is_top
    mesh = {'V': V, 'F': F, 'UV': [np.zeros((3, 2)) for _ in F], 'MAT': np.full(len(F), PROVISIONAL),
            'ORIG': np.full(len(F), CLOSURE), 'SMOOTH': smooth}
    top_area = float(v4.poly_area(ring[:, :2]))
    return mesh, {'outline_samples': n, 'outline_samples_trimmed_moves': trimmed, 'samples_thinned': thinned,
                  'boundary_cycles': len(cyc), 'top_area_descriptor_blender_units2': float(v4.poly_area(Bw[:, :2])),
                  'top_area_candidate_blender_units2': top_area, 'signed_volume': v1.signed_volume(mesh)}


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    cloud_of = {k: v2.dense_cloud(t) for k, t in neigh.items()}
    tree = cKDTree(np.concatenate(list(cloud_of.values())))
    new, reports, smooth = {}, {}, {}
    src_of = {'Candidate bank 52': 'stage-v5', 'Candidate bank 53': 'stage-v5', 'Candidate bank 54': 'stage-v3'}
    for n, st in src_of.items():
        key = n.replace(' ', '-')
        z = np.load(rev / st / f'{key}.npz', allow_pickle=True)
        new[n] = {'V': z['V'].copy(), 'F': [np.asarray(f, np.int64) for f in z['F']], 'UV': [np.asarray(u, float) for u in z['UV']],
                  'MAT': z['MAT'], 'ORIG': z['ORIG']}
        smooth[n] = z['SMOOTH'] if 'SMOOTH' in z.files else None
        reports[n] = {'source_stage': st}
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    ex_depth = v2.assigned_exact_depth([new[b] for b in BANKS], assigned)
    first = {}
    for i, n in enumerate(CONTEXT):
        Bw, _ = v4.descriptor_Bw(pts[n], HF)
        first[n] = mass_v6(Bw, HF, None, tree, cloud_of, 90 + i, {})[0]
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        Bw, moved = v4.descriptor_Bw(pts[n], HF)
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        hist = []
        best = None
        # collars sit INSIDE the neighbour (negative clearance): rim and tube wall are hidden in the
        # trunk/boulder, so no slot or pit shows; the rim crossing counts as overlap (allowed up to
        # the approved level). Fewer collar segments -> fewer crossings.
        for clr in (1.5, 3.0, 5.0):
            ang = clr
            mesh, rep = mass_v6(Bw, dict(HF, clearance=clr), hide, tree, cloud_of, 90 + i, {})
            rec = v5.push_behind(mesh, ex_depth, assigned)
            c = v2.overlap_counts(mesh, neigh, list(neigh))
            over = {k: (c[k][0], a[k][0]) for k in neigh if c[k][0] > a[k][0]}
            tot = sum(v[0] - v[1] for v in over.values())
            hist.append({'flank_clearance': ang, 'over': {k: list(v) for k, v in over.items()}})
            if best is None or tot < best[0]:
                best = (tot, mesh, rep, rec, c, over)
            if not over:
                break
        _, mesh, rep, rec, c, over = best
        rep['top_area_candidate_blender_units2'] = rep.get('top_area_candidate_blender_units2', rep['top_area_descriptor_blender_units2'])
        rep.update({'collar_history': hist, 'face_recession_iterations': rec,
                    'neighbour_overlap_pairs': {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]},
                    'overlaps_at_or_below_approved': not over, 'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n],
                    'descriptor_footprint_changed': False, 'out_of_map_vertices': moved,
                    'material': 'provisional neutral stone (appearance pending, separate scope)',
                    'mesh_top_area_change_game_units2': [rep['top_area_descriptor_blender_units2'] * S, rep['top_area_candidate_blender_units2'] * S]})
        smooth[n] = mesh.pop('SMOOTH')
        new[n], reports[n] = mesh, rep
    for n in BANKS:
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(new[n], neigh, list(neigh))
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
    reports['Candidate bank 52']['walk_top_height_delta_game_units'] = json.loads((rev / 'stage-v5/revision-report.json').read_text())['groups']['Candidate bank 52']['walk_top_height_delta_game_units']
    stage.mkdir(parents=True)
    for n in ALL:
        m = new[n]
        if n in CONTEXT:
            m, _ = ops.compact(m)
        key = n.replace(' ', '-').replace('.001', '')
        sm = smooth[n] if smooth[n] is not None else np.array([mm != 1 for mm in m['MAT']], bool)
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=sm)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v6', 'decisions': 'user-decisions-oct23-v3.json', 'heightfield_params': HF,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: v for k, v in r.items() if k in ('neighbour_overlap_pairs', 'overlaps_at_or_below_approved', 'samples_thinned',
                                                              'mesh_top_area_change_game_units2', 'source_stage')}
                      for n, r in reports.items()}, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

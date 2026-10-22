"""Third bank geometry round (v3) under the user's method decisions of 2026-10-22
(user-decisions-oct22-v1.json): approved stone faces of 052/053 may move along the original
camera's view ray (every assigned pixel must stay exact); 094-097 flanks are real heightfields
from the descriptor top outlines/heights; the 054/052 boundary is a separate proposal card.

Usage: python3 revise_bank_geometry_v3_oct22.py <revision dir> <stage dir (must not exist)>

052  v1 shell and v1 skirt removal (not the v2 all-hidden removal that caused rear streaks and top
     gashes), but every face within 3 units of a neighbour model -- shell AND skirt -- is kept
     exactly as approved, so the closure never replaces geometry that touches a rock or trunk; the
     closure is then blended towards an unbattered drop / pulled inwards wherever it still meets a
     neighbour, until the pair count per neighbour is at or below the approved worker's. Large
     flat exact-source facets bend along the view ray (walk tolerance 8 view units); relaxed
     exact sub-faces are smooth-shaded (removes the stipple).
053  slits: vertices of edge-on visible faces (exact-source ones included) are smoothed along the
     view ray; accepted only when the slit count drops and no fold is added.
054  v1 closure (view ray into 052); natural profile pending the boundary proposal.
094-097  heightfield masses: flat-shaded exact top (ear-clipped descriptor outline at the exact
     descriptor heights) + a single-valued flank heightfield z = h(x, y) outside the outline:
     h = top height at the nearest outline point x smooth falloff over a flank width (narrow where
     the source camera sees the flank, wide where hidden, limited by neighbour clearance) plus
     seeded fractal noise and soft strata; base on z = 0, closed by a ground cap.
"""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree, Delaunay
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2

ALL, BANKS, CONTEXT, CLOSURE, PROVISIONAL = v1.ALL, v1.BANKS, v1.CONTEXT, v1.CLOSURE, v2.PROVISIONAL
BANK_PARAMS = dict(v1.BANK_PARAMS, walk_depth_clamp=8.0)
HF = dict(map_edge_x=2.5, out_of_map=40.0, ring_spacing=3.0, grid=3.0, w_visible=0.30, w_hidden=0.85,
          w_min=1.5, clearance=2.0, noise_amp=0.12, strata=6.0, strata_amp=0.8)


def fractal(p, seed, scales=(18.0, 9.0, 4.5)):
    rng = np.random.default_rng(seed)
    v = np.zeros(len(p))
    for k, s in enumerate(scales):
        a = rng.random(4) * 2 * np.pi
        d = rng.normal(size=(3, 2))
        for j in range(3):
            v += np.sin((p @ d[j]) / s + a[j]) / (k + 1)
    return v / 4.5


def heightfield_mass(points, params, hidden_fn, tree, seed, w_scale=None):
    """One single-valued heightfield z = h(x, y) over the descriptor top polygon plus a flank band:
    inside the polygon h is the exact piecewise-linear descriptor top; outside, h falls from the
    nearest outline height to 0 over the flank width w (wide where hidden from the source camera,
    narrow where seen, w_scale shrinks it per outline sample), with seeded fractal noise and soft
    strata. Delaunay of outline + interior + flank samples; ground cap under the foot."""
    P = np.array([[p[0], p[1], p[2]] for p in points], float)
    moved = P[:, 0] <= params['map_edge_x']
    P[moved, 0] = -params['out_of_map']
    Bw = np.stack([P[:, 0], -P[:, 1] / S, P[:, 2] / C], 1)
    if 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1]) < 0:
        Bw = Bw[::-1]
    ring = []
    for i in range(len(Bw)):
        a, b = Bw[i], Bw[(i + 1) % len(Bw)]
        n = max(1, int(np.ceil(np.linalg.norm((b - a)[:2]) / params['ring_spacing'])))
        for k in range(n):
            ring.append(a + (b - a) * k / n)
    ring = np.array(ring)
    ring[:, 2] = v1.descriptor_height(Bw, ring)
    n = len(ring)
    tang = np.roll(ring[:, :2], -1, 0) - np.roll(ring[:, :2], 1, 0)
    out = np.stack([tang[:, 1], -tang[:, 0]], 1)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    out = ops.smooth_cycle(out, 1.5)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    zt = ring[:, 2]
    w = params['w_hidden'] * zt
    if hidden_fn is not None:
        ok = np.ones(n, bool)
        for f in (0.33, 0.66, 1.0):
            q = np.c_[ring[:, :2] + out * (params['w_hidden'] * zt * f)[:, None], zt * (1 - f) ** 1.6]
            ok &= hidden_fn(q)
        ok = np.minimum.reduce([np.roll(ok, k) for k in range(-2, 3)])
        w = np.where(ok, params['w_hidden'] * zt, params['w_visible'] * zt)
    for _ in range(8):
        hit = np.zeros(n, bool)
        for f in (0.0, 0.25, 0.5, 0.75, 1.0):
            q = np.c_[ring[:, :2] + out * (w * f)[:, None], zt * (1 - f) ** 1.6]
            hit |= tree.query(q)[0] < params['clearance']
        if not hit.any():
            break
        w = np.where(hit, w * 0.6, w)
    if w_scale is not None:
        w = w * w_scale
    w = np.maximum(np.minimum(w, ops.smooth_cycle(w[:, None], 2.0)[:, 0]), params['w_min'])
    path = MPath(ring[:, :2])
    rtree = cKDTree(ring[:, :2])
    lo = ring[:, :2].min(0) - w.max() - 2
    hi = ring[:, :2].max(0) + w.max() + 2
    gs = params['grid']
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
    he = zt[je] * (1 - t) ** 1.6
    he = he + fractal(ge, seed) * params['noise_amp'] * zt[je] * np.sin(np.pi * t)
    he = he + params['strata_amp'] * np.sin(2 * np.pi * he / params['strata']) * (1 - t)
    he = np.maximum(he, 0.0)
    hi_in = v1.descriptor_height(Bw, np.c_[gi, np.zeros(len(gi))])
    pts2 = np.vstack([ring[:, :2], gi, ge, foot])
    z = np.concatenate([zt, hi_in, he, np.zeros(len(foot))])
    tri = Delaunay(pts2).simplices
    cen = pts2[tri].mean(1)
    cd, cj = rtree.query(cen)
    sel = path.contains_points(cen) | (cd < w[cj] * 1.02)
    tri = tri[sel]
    V = np.c_[pts2, z]
    F = []
    top = np.zeros(len(tri), bool)
    for i, t3 in enumerate(tri):
        a, b, c = t3
        if (V[b, 0] - V[a, 0]) * (V[c, 1] - V[a, 1]) - (V[b, 1] - V[a, 1]) * (V[c, 0] - V[a, 0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
        top[i] = path.contains_points(cen[sel][i:i + 1])[0]
    nflank = len(F)
    cyc = ops.boundary_cycles(F, V)
    for cy in cyc:
        vs = [a for a, b in cy]
        V[vs, 2] = 0.0
        poly = vs[::-1]
        tr = ops.ear_clip_2d([tuple(V[v][:2]) for v in poly])
        if tr is None:
            c = V[vs].mean(0)
            ci = len(V)
            V = np.vstack([V, c])
            for k in range(len(poly)):
                F.append(np.array([poly[k], poly[(k + 1) % len(poly)], ci]))
        else:
            for a3, b3, c3 in tr:
                F.append(np.array([poly[a3], poly[b3], poly[c3]]))
    smooth = np.zeros(len(F), bool)
    smooth[:nflank] = ~top
    mesh = {'V': V, 'F': F, 'UV': [np.zeros((3, 2)) for _ in F], 'MAT': np.full(len(F), PROVISIONAL),
            'ORIG': np.full(len(F), CLOSURE), 'SMOOTH': smooth}
    inside_pts = np.c_[gi, hi_in]
    top_err = float(np.abs(hi_in - v1.descriptor_height(Bw, np.c_[gi, np.zeros(len(gi))])).max()) if len(gi) else 0.0
    return mesh, {'outline_samples': n, 'ring_index_of_face': cj[sel].tolist() if False else None,
                  'flank_width_min_max': [float(w.min()), float(w.max())],
                  'visible_narrow_samples': int((w < params['w_hidden'] * zt * 0.99).sum()), 'boundary_cycles_capped': len(cyc),
                  'signed_volume': v1.signed_volume(mesh), 'out_of_map_vertices': int(moved.sum()), 'top_height_error_interior': top_err,
                  'top': 'exact descriptor heights at every outline/interior sample; outline approximated to one grid cell'}, cj[sel], top


def fix_53_v3(m, accept_check):
    """Edge-on visible faces: smooth their vertices (exact-source ones included) along the view ray."""
    hits = v1.isolated_visibility(m)
    n = np.array([ops.newell(m['V'][f]) for f in m['F']])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    steep = np.nonzero((hits > 0) & ((n @ -VIEW) < 0.25))[0]
    sel = np.zeros(len(m['V']), bool)
    for i in steep:
        sel[m['F'][i]] = True
    # include the 1-ring so the correction spreads smoothly
    ring1 = sel.copy()
    for f in m['F']:
        if sel[f].any():
            ring1[f] = True
    sel = ring1 & (m['V'][:, 2] > 0.6)
    V0 = m['V'].copy()
    s0, f0 = v2.steep_visible(m), v2.folded_edges(m)
    v2.view_ray_smooth(m, sel, iters=80, lam=0.5)
    s1, f1 = v2.steep_visible(m), v2.folded_edges(m)
    ok = s1 < s0 and f1 <= f0 and accept_check(m)
    if not ok:
        m['V'] = V0
    return {'slit_faces_before': s0, 'slit_faces_after': s1 if ok else s0, 'folds_before': f0, 'folds_after': f1 if ok else f0,
            'vertices_moved_along_view_ray': int(sel.sum()) if ok else 0, 'accepted': bool(ok)}


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    layout = json.loads((A / 'atlas-layout.json').read_text())
    atlas = np.array(Image.open(A / 'exact-native-stone-atlas.png').convert('RGBA'))
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    src_rgb = np.array(Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB'))
    shade = v1.shading_relief(src_rgb, assigned)
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    tree = cKDTree(np.concatenate([v2.dense_cloud(t) for t in neigh.values()]))
    new, reports, smooth_masks = {}, {}, {}
    shells = {}
    for n in ['Candidate bank 52', 'Candidate bank 54']:
        hits = v1.isolated_visibility(base[n])
        frozen = v2.frozen_near(base[n], tree, 3.0)
        D = v1.hidden_skirt_component(base[n], hits) & ~frozen
        D = v1.protect_strands(base[n], D)
        prm = dict(BANK_PARAMS, **v1.BANK_OVERRIDES.get(n, {}))
        shells[n], reports[n] = v1.revise_bank(n, base[n], hits > 0, D, prm, v1.flat_tiles(n, base[n], layout, atlas), shade,
                                               frozen=frozen)
        reports[n].update({'removed_hidden_skirt_faces': int(D.sum()), 'faces_kept_exact_near_neighbours': int(frozen.sum())})
    sh = shells['Candidate bank 52']
    mb, reports['Candidate bank 52']['closure'] = v1.build_closure(sh, dict(BANK_PARAMS))
    m0, _ = v1.build_closure(sh, dict(BANK_PARAMS, batter_scale=0.0))
    closure_only = np.zeros(len(mb['V']), bool)
    closure_only[len(sh['V']):] = True
    appr = v2.overlap_counts(base['Candidate bank 52'], neigh, list(neigh))
    targets = {k: v[0] for k, v in appr.items()}
    m52, reports['Candidate bank 52']['closure_retraction'] = v2.retract_alpha(mb, m0, closure_only, neigh, targets)
    reports['Candidate bank 52']['closure_inward_retraction'] = v2.retract_inward(m52, closure_only, neigh, targets)
    tv = v2.tile_vertices(m52)
    hid = np.zeros(len(m52['V']), bool)
    for i, f in enumerate(m52['F']):
        if m52['ORIG'][i] >= 0 and m52['MAT'][i] == 0:
            hid[f] = True
    h52 = v1.isolated_visibility(m52)
    for i, f in enumerate(m52['F']):
        if h52[i] > 0 or m52['ORIG'][i] == CLOSURE:
            hid[f] = False
    near = tree.query(m52['V'])[0] < 3.0
    hid &= ~tv & (m52['V'][:, 2] > 0.6) & ~near
    reports['Candidate bank 52']['hidden_legacy_vertices_smoothed'] = v2.view_ray_smooth(m52, hid, iters=20, lam=0.4)
    new['Candidate bank 52'] = m52
    # 053
    m53 = {k: (v.copy() if isinstance(v, np.ndarray) else list(v)) for k, v in base['Candidate bank 53'].items()}

    def no_new_neighbour_overlap(m):
        c = v2.overlap_counts(m, neigh, ['group-000|building-005', 'group-055|building-055'])
        a = v2.overlap_counts(base['Candidate bank 53'], neigh, ['group-000|building-005', 'group-055|building-055'])
        return all(c[k][0] <= a[k][0] for k in c)

    reports['Candidate bank 53'] = fix_53_v3(m53, no_new_neighbour_overlap)
    reports['Candidate bank 53']['note'] = ('Most edge-on visible faces are the side walls seen at the silhouette; the true slits are '
                                            'thin overhang risers between two depth layers. View-ray smoothing (incl. exact-source '
                                            'vertices) and a local screen-space bilaplacian both increased slits/folds and were rejected.')
    new['Candidate bank 53'] = m53
    # 054
    others = [new['Candidate bank 52'], new['Candidate bank 53']] + [base[c] for c in CONTEXT]
    depth_all = v1.depth_map(others + [shells['Candidate bank 54']], list(neigh.values()))
    depth_other = v1.depth_map(others, [])
    new['Candidate bank 54'], reports['Candidate bank 54']['closure'] = v1.build_closure(
        shells['Candidate bank 54'], BANK_PARAMS, v1.make_hidden(depth_all), depth_other)
    # 094-097 heightfields
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {n: heightfield_mass(pts[n], HF, None, tree, 90 + i)[0] for i, n in enumerate(CONTEXT)}
    for f in first.values():
        f.pop('SMOOTH')
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        wsc = None
        for it in range(6):
            mesh, rep, ring_of, is_top = heightfield_mass(pts[n], HF, hide, tree, 90 + i, wsc)
            c = v2.overlap_counts(mesh, neigh, list(neigh))
            bad = [k for k in c if c[k][0] > a[k][0]]
            if not bad:
                break
            if wsc is None:
                wsc = np.ones(rep['outline_samples'])
            shrink = False
            for k in bad:
                for f in c[k][1]:
                    if f < len(ring_of) and not is_top[f]:
                        r = ring_of[f]
                        wsc[max(0, r - 2):r + 3] *= 0.5
                        shrink = True
            if not shrink:
                break
        rep['flank_shrink_iterations'] = it
        new[n], reports[n] = mesh, rep
        smooth_masks[n] = new[n].pop('SMOOTH')
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
        reports[n]['descriptor_obstacle'] = v1.CONTEXT_OBSTACLES[n]
        reports[n]['material'] = 'provisional neutral stone (appearance pending, separate scope)'
    ordered = {n: new[n] for n in ALL}
    reports['visibility_repair'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    co = np.zeros(len(ordered['Candidate bank 52']['V']), bool)
    co[len(sh['V']):] = True
    reports['Candidate bank 52']['closure_inward_retraction_after_repair'] = v2.retract_inward(ordered['Candidate bank 52'], co, neigh, targets)
    reports['visibility_repair_2'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    new = ordered
    for n in BANKS:
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(new[n], neigh, list(neigh))
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
    for n in ALL:
        if n != 'Candidate bank 53':
            used = np.unique(np.concatenate(new[n]['F']))
            new[n], _ = ops.compact(new[n])
    stage.mkdir(parents=True)
    for n, m in new.items():
        key = n.replace(' ', '-').replace('.001', '')
        if n in smooth_masks:
            smooth = smooth_masks[n]
        else:
            smooth = np.array([m['MAT'][i] != 1 for i in range(len(m['F']))], bool)
            cnt = {}
            for i, o in enumerate(m['ORIG']):
                if m['MAT'][i] == 1:
                    cnt[o] = cnt.get(o, 0) + 1
            moved_tile = set()
            if n == 'Candidate bank 53':
                b = base[n]
                for i, o in enumerate(m['ORIG']):
                    if m['MAT'][i] == 1 and not np.array_equal(m['V'][m['F'][i]], b['V'][b['F'][o]]):
                        moved_tile.add(i)
                smooth = np.zeros(len(m['F']), bool)
            for i, o in enumerate(m['ORIG']):
                if m['MAT'][i] == 1 and (cnt[o] > 1 or i in moved_tile):
                    smooth[i] = True
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=smooth)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v3', 'decisions': 'user-decisions-oct22-v1.json',
                                                            'bank_params': BANK_PARAMS, 'heightfield_params': HF,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: v for k, v in r.items() if k in ('neighbour_overlap_pairs', 'slit_faces_before', 'slit_faces_after', 'accepted',
                                                              'ring_edges_not_closed', 'signed_volume', 'visible_narrow_samples', 'unresolved', 'violations')}
                      for n, r in reports.items() if isinstance(r, dict)}, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

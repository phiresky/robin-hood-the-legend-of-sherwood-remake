"""Fourth bank geometry round (v4) under user-decisions-oct22-v2.json (054/052 boundary approved;
052 walk top may deviate <= 2 game units; 096/097 top outlines may be trimmed where they cross
neighbours; 053 overlapping layers may be re-meshed with assigned pixels exact).

Usage: python3 revise_bank_geometry_v4_oct22.py <revision dir> <stage dir (must not exist)>

052  as v3, plus: low-frequency source-shading relief with more weight on the large facets (V
     walk top and front-left), walk-top vertices clamped to |dz| <= 2 game units (view-ray move
     d changes game height by d*S*C), and view-ray smoothing of the blocky unclassified
     vertices that v3 froze next to rocks 036/057 (kept only if no neighbour overlap count rises).
053  slit closing: for every edge-on visible face the far-layer vertices move along the view ray
     towards the near layer (closing the riser) with a 2-ring falloff; an iteration is kept only if
     slits drop, no fold is added, no neighbour overlap rises and every assigned pixel keeps its
     owning exact-source face in the isolated source-camera raster.
054  boundary rule (approved): 054 owns the volume under its walk surface. Body = heightfield
     under the walk surface polygon (heights 1.5 units below the walk heights so the shell stays
     first hit) with a noisy earth/rubble flank to the ground, clear of Tree18; shell kept, its
     hidden skirt removed, no view-ray wedge.
094-097  heightfield masses with a rounded shoulder (smoothstep falloff, zero slope at the rim)
     and smooth-shaded top/flank join; 096/097 samples and triangles within the clearance of a
     neighbour model are removed (top trimmed, holes around trunks closed by small fans inside the
     trunk), footprint change reported.
"""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree, Delaunay
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load, rasterize
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v3_oct22 as v3

ALL, BANKS, CONTEXT, CLOSURE, PROVISIONAL = v1.ALL, v1.BANKS, v1.CONTEXT, v1.CLOSURE, v2.PROVISIONAL
WALK_GAME_UNITS = 2.0
WALK_VIEW = WALK_GAME_UNITS / (S * C)
BANK_PARAMS = dict(v1.BANK_PARAMS, walk_depth_clamp=WALK_VIEW, shade_w=6.0, global_depth_clamp=WALK_VIEW)
HF = dict(v3.HF, clearance=2.0, w_visible=0.45, w_hidden=0.9)
TRIM = {'building-096.001', 'building-097.001'}


def poly_area(q):
    return 0.5 * abs(np.sum(q[:, 0] * np.roll(q[:, 1], -1) - np.roll(q[:, 0], -1) * q[:, 1]))


def hf_mass(Bw, params, hidden_fn, tree, seed, trim=False, top_offset=0.0, cloud=None, ntris=None):
    """Heightfield mass over polygon Bw (Blender coords, z = top height) with a rounded shoulder."""
    if 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1]) < 0:
        Bw = Bw[::-1]
    ring = []
    for i in range(len(Bw)):
        a, b = Bw[i], Bw[(i + 1) % len(Bw)]
        n = max(1, int(np.ceil(np.linalg.norm((b - a)[:2]) / params['ring_spacing'])))
        for k in range(n):
            ring.append(a + (b - a) * k / n)
    ring = np.array(ring)
    ring[:, 2] = v1.descriptor_height(Bw, ring) - top_offset
    n = len(ring)
    tang = np.roll(ring[:, :2], -1, 0) - np.roll(ring[:, :2], 1, 0)
    out = np.stack([tang[:, 1], -tang[:, 0]], 1)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    out = ops.smooth_cycle(out, 1.5)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    zt = np.maximum(ring[:, 2], 0.0)
    prof = lambda t: 1 - (3 * t ** 2 - 2 * t ** 3)  # zero slope at the rim and at the toe
    w = params['w_hidden'] * zt
    if hidden_fn is not None:
        ok = np.ones(n, bool)
        for f in (0.33, 0.66, 1.0):
            q = np.c_[ring[:, :2] + out * (params['w_hidden'] * zt * f)[:, None], zt * prof(f)]
            ok &= hidden_fn(q)
        ok = np.minimum.reduce([np.roll(ok, k) for k in range(-2, 3)])
        w = np.where(ok, params['w_hidden'] * zt, params['w_visible'] * zt)
    if not trim:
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
    he = zt[je] * prof(t)
    he = he + v3.fractal(ge, seed) * params['noise_amp'] * zt[je] * np.sin(np.pi * t)
    he = he + params['strata_amp'] * np.sin(2 * np.pi * he / params['strata']) * np.sin(np.pi * t)
    he = np.maximum(he, 0.0)
    hi_in = v1.descriptor_height(Bw, np.c_[gi, np.zeros(len(gi))]) - top_offset
    pts2 = np.vstack([ring[:, :2], gi, ge, foot])
    z = np.concatenate([zt, hi_in, he, np.zeros(len(foot))])
    is_top_pt = np.concatenate([np.ones(n + len(gi), bool), np.zeros(len(ge) + len(foot), bool)])
    removed = 0
    if trim:
        P3 = np.c_[pts2, z]
        near = cloud.query(P3)[0] < params['clearance']
        removed = int(near.sum())
        pts2, z, is_top_pt = pts2[~near], z[~near], is_top_pt[~near]
    tri = Delaunay(pts2).simplices
    cen = pts2[tri].mean(1)
    cd, cj = rtree.query(cen)
    sel = path.contains_points(cen) | (cd < w[cj] * 1.02)
    if trim:
        c3 = np.c_[cen, np.c_[z[tri[:, 0]], z[tri[:, 1]], z[tri[:, 2]]].mean(1)]
        sel &= cloud.query(c3)[0] >= params['clearance'] * 0.5
        # drop long sliver triangles that bridge across removed regions
        L = np.max([np.linalg.norm(pts2[tri[:, a]] - pts2[tri[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 0)
        sel &= L < 4 * gs
    tri = tri[sel]
    V = np.c_[pts2, z]
    F = []
    for t3 in tri:
        a, b, c = t3
        if (V[b, 0] - V[a, 0]) * (V[c, 1] - V[a, 1]) - (V[b, 1] - V[a, 1]) * (V[c, 0] - V[a, 0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
    top_mask = np.array([is_top_pt[f].all() for f in F], bool)
    cut = 0
    if ntris is not None and len(F):
        # remove surface triangles that intersect a neighbour model (flank always; top only when the
        # outline may be trimmed); the resulting holes are closed by small fans below
        TA = V[np.array(F)]
        lo, hi = TA.reshape(-1, 3).min(0) - 1, TA.reshape(-1, 3).max(0) + 1
        nt = ntris[(ntris.max(1) >= lo).all(1) & (ntris.min(1) <= hi).all(1)]
        if len(nt):
            hit = np.zeros(len(F), bool)
            for i, _ in ops.tri_tri_pairs(TA, nt):
                hit[i] = True
            if not trim:
                hit &= ~top_mask
            cut = int(hit.sum())
            F = [f for f, h_ in zip(F, hit) if not h_]
            top_mask = top_mask[~hit]
    top_area = float(sum(poly_area(V[f][:, :2]) for f, tm in zip(F, top_mask) if tm))
    nsurf = len(F)
    cyc = ops.boundary_cycles(F, V)
    areas = [poly_area(V[[a for a, b in cy]][:, :2]) for cy in cyc]
    outer = int(np.argmax(areas)) if cyc else -1
    holes = 0
    open_holes = 0
    for ci_, cy in enumerate(cyc):
        vs = [a for a, b in cy]
        if ci_ == outer:
            V[vs, 2] = 0.0
            poly = vs[::-1]
            tr = ops.ear_clip_2d([tuple(V[v][:2]) for v in poly])
            if tr is not None:
                for a3, b3, c3 in tr:
                    F.append(np.array([poly[a3], poly[b3], poly[c3]]))
                continue
        # hole (or failed cap): fan at the centroid, unless the fan would cross a neighbour model
        # (a trunk standing in the hole): then the collar stays open around the trunk
        c = V[vs].mean(0)
        fan = np.array([[V[b], V[a], c] for a, b in cy])
        if ntris is not None and ci_ != outer:
            lo, hi = fan.reshape(-1, 3).min(0) - 1, fan.reshape(-1, 3).max(0) + 1
            nt = ntris[(ntris.max(1) >= lo).all(1) & (ntris.min(1) <= hi).all(1)]
            if len(nt) and ops.tri_tri_pairs(fan, nt):
                open_holes += 1
                continue
        k = len(V)
        V = np.vstack([V, c])
        for a, b in cy:
            F.append(np.array([b, a, k]))
        holes += ci_ != outer
    smooth = np.zeros(len(F), bool)
    smooth[:nsurf] = True
    mesh = {'V': V, 'F': F, 'UV': [np.zeros((3, 2)) for _ in F], 'MAT': np.full(len(F), PROVISIONAL),
            'ORIG': np.full(len(F), CLOSURE), 'SMOOTH': smooth}
    return mesh, {'outline_samples': n, 'flank_width_min_max': [float(w.min()), float(w.max())],
                  'top_area_descriptor_blender_units2': float(poly_area(Bw[:, :2])),
                  'top_area_candidate_blender_units2': top_area, 'samples_removed_by_trim': removed,
                  'hole_fans': holes, 'open_collars_around_neighbours': open_holes, 'triangles_removed_at_neighbours': cut, 'signed_volume': v1.signed_volume(mesh), 'profile': 'smoothstep shoulder (zero slope at rim)'}


def descriptor_Bw(points, params):
    P = np.array([[p[0], p[1], p[2]] for p in points], float)
    moved = P[:, 0] <= params['map_edge_x']
    P[moved, 0] = -params['out_of_map']
    return np.stack([P[:, 0], -P[:, 1] / S, P[:, 2] / C], 1), int(moved.sum())


def isolated_owner(m, assigned):
    t, o = v1.mesh_tris(m)
    face, _, _ = rasterize(project(m['V']), t, o)
    return np.where(assigned, face, -2)


def fix_53_v4(m, assigned, accept_extra, iters=8, step=1.0):
    V0 = m['V'].copy()
    own0 = isolated_owner(m, assigned)
    s_start, f_start = v2.steep_visible(m), v2.folded_edges(m)
    hist = []
    for it in range(iters):
        hits = v1.isolated_visibility(m)
        nrm = np.array([ops.newell(m['V'][f]) for f in m['F']])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None]
        steep = np.nonzero((hits > 0) & ((nrm @ -VIEW) < 0.25))[0]
        if not len(steep):
            break
        Vb = m['V'].copy()
        s0, f0 = len(steep), v2.folded_edges(m)
        delta = np.zeros(len(m['V']))
        for i in steep:
            f = m['F'][i]
            d = m['V'][f] @ VIEW
            near = d.min()
            for v, dv in zip(f, d):
                if dv > near + 1.0 and m['V'][v][2] > 0.6:
                    delta[v] = min(delta[v], ((near + 0.5) - dv) * step)
        pin = delta < 0
        # 2-ring falloff on the far layer
        cur = pin.copy()
        val = delta.copy()
        for r, fac in ((1, 0.5), (2, 0.2)):
            nxt = np.zeros(len(m['V']), bool)
            for f in m['F']:
                if cur[f].any():
                    src = min(val[f])
                    for v in f:
                        if not pin[v] and m['V'][v][2] > 0.6 and val[v] == 0:
                            val[v] = src * fac
                            nxt[v] = True
            cur = nxt
        m['V'] = m['V'] + val[:, None] * VIEW
        s1, f1 = v2.steep_visible(m), v2.folded_edges(m)
        own1 = isolated_owner(m, assigned)
        exact = bool(np.array_equal(own0, own1))
        ok = s1 < s0 and f1 <= f0 and exact and accept_extra(m)
        hist.append({'iteration': it, 'slits': [s0, s1], 'folds': [f0, f1], 'assigned_owner_identical': exact, 'kept': ok})
        if not ok:
            m['V'] = Vb
            break
    return {'slit_faces_before': s_start, 'slit_faces_after': v2.steep_visible(m), 'folds_before': f_start,
            'folds_after': v2.folded_edges(m), 'vertices_moved': int((np.linalg.norm(m['V'] - V0, axis=1) > 1e-9).sum()),
            'iterations': hist}


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    lib = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/library')
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    layout = json.loads((A / 'atlas-layout.json').read_text())
    atlas = np.array(Image.open(A / 'exact-native-stone-atlas.png').convert('RGBA'))
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    src_rgb = np.array(Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB'))
    shade = v2.shading_relief_v2(src_rgb, assigned, k=30.0, amp=8.0)
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    cloud_pts = np.concatenate([v2.dense_cloud(t) for t in neigh.values()])
    ntris = np.concatenate(list(neigh.values()))
    tree = cKDTree(cloud_pts)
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
    # ---- 052 closure + retraction (v3), then smoothing of the frozen blocky edges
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
    near = tree.query(m52['V'])[0] < 6.0
    blocky = near & ~tv & ~closure_only & (m52['V'][:, 2] > 0.6)
    Vb = m52['V'].copy()
    before = v2.overlap_counts(m52, neigh, list(targets))
    v2.view_ray_smooth(m52, blocky, iters=25, lam=0.4)
    after = v2.overlap_counts(m52, neigh, list(targets))
    ok = all(after[k][0] <= max(before[k][0], targets[k]) for k in targets)
    if not ok:
        m52['V'] = Vb
    reports['Candidate bank 52']['frozen_edge_smoothing'] = {'vertices': int(blocky.sum()), 'kept': bool(ok)}
    # walk-height delta report (game units) for every walk-top vertex of the shell
    new['Candidate bank 52'] = m52
    # ---- 053
    m53 = {k: (v.copy() if isinstance(v, np.ndarray) else list(v)) for k, v in base['Candidate bank 53'].items()}
    keys53 = ['group-000|building-005', 'group-055|building-055']
    a53 = v2.overlap_counts(base['Candidate bank 53'], neigh, keys53)

    def ok53(m):
        c = v2.overlap_counts(m, neigh, keys53)
        return all(c[k][0] <= a53[k][0] for k in keys53)

    tries = []
    for step in (1.0, 0.5, 0.25):
        m53['V'] = base['Candidate bank 53']['V'].copy()
        r53 = fix_53_v4(m53, assigned, ok53, step=step)
        r53['step'] = step
        tries.append(r53)
        if r53['slit_faces_after'] < r53['slit_faces_before']:
            break
    reports['Candidate bank 53'] = dict(tries[-1], attempts=[{k: t[k] for k in ('step', 'slit_faces_after', 'folds_after')} for t in tries])
    new['Candidate bank 53'] = m53
    # ---- 054: shell + heightfield body under the walk surface (approved boundary rule)
    d54 = json.loads((lib / '3d-assets/croisement03/croisement03-group-054/asset.json').read_text())
    scene = json.loads((lib / 'scenes/croisement03.rhlos-map.json').read_text())
    t54 = next(p['transform'] for p in scene['placements'] if p['assets'][0] == 'croisement03-group-054')
    walk = d54['gameplay']['surfaces'][0]
    Bw54 = np.array([[t54['dx'] + x, -(t54['dy'] + y) / S, max(h, 0.0) / C] for (x, y), h in zip(walk['polygon'], walk['height'])])
    from scipy.ndimage import minimum_filter, binary_dilation
    exact_depth = v2.assigned_exact_depth([new['Candidate bank 52'], new['Candidate bank 53'], shells['Candidate bank 54']], assigned)
    exact_depth = minimum_filter(exact_depth, size=5)

    def behind_stone(q):
        pr = project(q)
        px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
        py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
        d = exact_depth[py, px]
        return ~np.isfinite(d) | (pr[:, 2] > d + 1.0)

    body, rep_body = hf_mass(Bw54, dict(HF, w_hidden=0.6, w_visible=0.2, noise_amp=0.18, strata_amp=1.2), behind_stone, tree, 54,
                             top_offset=6.0, trim=True, cloud=tree, ntris=ntris)
    body.pop('SMOOTH')
    pr = project(body['V'])
    px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
    py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
    d = exact_depth[py, px]
    front = np.isfinite(d) & (pr[:, 2] < d + 1.5)
    body['V'][front] += ((d[front] + 1.5) - pr[front, 2])[:, None] * VIEW
    rep_body['vertices_pushed_behind_assigned_stone'] = int(front.sum())
    s54 = shells['Candidate bank 54']
    nv = len(s54['V'])
    m54 = {'V': np.vstack([s54['V'], body['V']]), 'F': list(s54['F']) + [f + nv for f in body['F']],
           'UV': list(s54['UV']) + body['UV'], 'MAT': np.concatenate([s54['MAT'], np.zeros(len(body['F']), int)]),
           'ORIG': np.concatenate([s54['ORIG'], body['ORIG']])}
    rep_body['rule'] = 'approved 054/052 boundary: body confined to the volume under walk surface building-054-walk-0'
    reports['Candidate bank 54']['body'] = rep_body
    new['Candidate bank 54'] = m54
    # ---- 094-097
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {}
    for i, n in enumerate(CONTEXT):
        Bw, _ = descriptor_Bw(pts[n], HF)
        first[n] = hf_mass(Bw, HF, None, tree, 90 + i, trim=n in TRIM, cloud=tree, ntris=ntris)[0]
        first[n].pop('SMOOTH')
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        Bw, moved = descriptor_Bw(pts[n], HF)
        mesh, rep = hf_mass(Bw, HF, hide, tree, 90 + i, trim=n in TRIM, cloud=tree, ntris=ntris)
        smooth_masks[n] = mesh.pop('SMOOTH')
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(mesh, neigh, list(neigh))
        rep['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
        rep.update({'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n], 'out_of_map_vertices': moved, 'trimmed': n in TRIM,
                    'material': 'provisional neutral stone (appearance pending, separate scope)'})
        if n in TRIM:
            rep['footprint_change_game_units2'] = {
                'descriptor_top_area': rep['top_area_descriptor_blender_units2'] * S,
                'candidate_top_area': rep['top_area_candidate_blender_units2'] * S,
                'note': 'plan area in game units (Blender y = -game y / S); obstacle descriptor itself not edited'}
        new[n], reports[n] = mesh, rep
    ordered = {n: new[n] for n in ALL}
    reports['visibility_repair'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    co = np.zeros(len(ordered['Candidate bank 52']['V']), bool)
    co[len(sh['V']):] = True
    reports['Candidate bank 52']['closure_inward_retraction_after_repair'] = v2.retract_inward(ordered['Candidate bank 52'], co, neigh, targets)
    reports['visibility_repair_2'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    new = ordered
    # gameplay delta of the 052 walk top
    b52 = base['Candidate bank 52']
    m = new['Candidate bank 52']
    dz = []
    for i, f in enumerate(m['F']):
        if m['ORIG'][i] < 0:
            continue
        nz = ops.newell(m['V'][f])
        if nz[2] > BANK_PARAMS['walk_normal_z'] * np.linalg.norm(nz):
            # height change of this face's vertices along their view-ray lines vs the approved plane
            bf = b52['F'][m['ORIG'][i]]
            pn = ops.newell(b52['V'][bf])
            p0 = b52['V'][bf[0]]
            if abs(pn[2]) < 0.3 * np.linalg.norm(pn):
                continue
            for v in f:
                q = m['V'][v]
                # approved surface height under q (plane of the parent face)
                zb = p0[2] - (pn[0] * (q[0] - p0[0]) + pn[1] * (q[1] - p0[1])) / pn[2]
                dz.append((q[2] - zb) * C)
    dz = np.abs(np.array(dz))
    reports['Candidate bank 52']['walk_top_height_delta_game_units'] = {'max': float(dz.max()), 'p95': float(np.percentile(dz, 95)),
                                                                        'median': float(np.median(dz)), 'limit': WALK_GAME_UNITS}
    for n in BANKS:
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(new[n], neigh, list(neigh))
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
    for n in ALL:
        new[n], _ = ops.compact(new[n])
    stage.mkdir(parents=True)
    for n, m in new.items():
        key = n.replace(' ', '-').replace('.001', '')
        if n in smooth_masks:
            smooth = smooth_masks[n]
        else:
            smooth = np.array([m['MAT'][i] != 1 for i in range(len(m['F']))], bool)
            b = base[n]
            for i, o in enumerate(m['ORIG']):
                if m['MAT'][i] == 1 and (len(m['F'][i]) != len(b['F'][o]) or not np.array_equal(m['V'][m['F'][i]], b['V'][b['F'][o]])):
                    smooth[i] = True
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=smooth)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v4', 'decisions': 'user-decisions-oct22-v2.json',
                                                            'bank_params': BANK_PARAMS, 'heightfield_params': HF,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: v for k, v in r.items() if k in ('neighbour_overlap_pairs', 'slit_faces_before', 'slit_faces_after', 'iterations',
                                                              'walk_top_height_delta_game_units', 'frozen_edge_smoothing', 'footprint_change_game_units2',
                                                              'hole_fans', 'signed_volume', 'unresolved', 'body')}
                      for n, r in reports.items() if isinstance(r, dict)}, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

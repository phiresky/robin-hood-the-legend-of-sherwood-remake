"""Fifth bank geometry round (v5) within user-decisions-oct22-v2.json.

Usage: python3 revise_bank_geometry_v5_oct23.py <revision dir> <stage dir (must not exist)>

052  v4 shell; the exact-pixel repair may not move shell vertices (only closure vertices); the
     2-game-unit walk bound is applied LAST: for every vertex of a final up-facing shell face the
     view-ray displacement d from its approved position is limited so that its height change
     against the approved parent face plane, |C * d * (-S + C * n_y / n_z)|, is <= 2.
053  re-topology: around every unclassified slit face (visible face seen edge-on) the connected
     visible unclassified faces within 5 px whose pixels are all unassigned are removed and the
     hole is re-triangulated in source-screen space (ear clip, new bridging faces between the lip
     and the far layer, same union footprint); kept per slit only if slits drop, no fold is added
     and every assigned pixel keeps its owning exact-source face.
054/094-097  neighbour-wrapping heightfields: a sample column that contains a neighbour model
     between the ground and the surface (+clearance) becomes a tube hole whose rim is a collar ring
     sampled around the neighbour's cross-section at clearance; the tube wall drops vertically to
     the ground; ground-cap triangles touching a neighbour are dropped (on the terrain, never
     visible). 054 body: confined under its walk surface, every vertex behind its own shell or
     behind other approved geometry in the original camera; if it would show, it is pulled in
     until hidden; nothing below z = 0; only the largest connected piece is kept.
"""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree, Delaunay
from scipy.ndimage import minimum_filter
from matplotlib.path import Path as MPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load, rasterize
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1
import revise_bank_geometry_v2_oct22 as v2
import revise_bank_geometry_v3_oct22 as v3
import revise_bank_geometry_v4_oct22 as v4

ALL, BANKS, CONTEXT, CLOSURE, PROVISIONAL = v1.ALL, v1.BANKS, v1.CONTEXT, v1.CLOSURE, v2.PROVISIONAL
BRIDGE = -3
WALK_GAME = 2.0
HF = dict(v4.HF, clearance=1.0, collar_angles=20)


# ---------------------------------------------------------------- 052 walk bound applied last
def walk_bound(m, base, V_before, limit=WALK_GAME, lim_nz=0.85):
    shell = m['ORIG'] >= 0
    for _ in range(12):
        allow = np.full(len(m['V']), np.inf)
        for i, f in enumerate(m['F']):
            if not shell[i]:
                continue
            nz = ops.newell(m['V'][f])
            if nz[2] <= lim_nz * np.linalg.norm(nz):
                continue
            pn = ops.newell(base['V'][base['F'][m['ORIG'][i]]])
            if abs(pn[2]) < 0.3 * np.linalg.norm(pn):
                continue
            k = abs(C * (-S + C * pn[1] / pn[2]))
            for v in f:
                allow[v] = min(allow[v], limit / max(k, 1e-9))
        idx = np.nonzero(np.isfinite(allow) & (np.arange(len(m['V'])) < len(V_before)))[0]
        d = (m['V'][idx] - V_before[idx]) @ VIEW
        over = np.abs(d) > allow[idx] * 0.999
        if not over.any():
            break
        dn = np.clip(d, -allow[idx] * 0.999, allow[idx] * 0.999)
        m['V'][idx[over]] = V_before[idx[over]] + dn[over][:, None] * VIEW
    # hard guarantee: any vertex of an up-facing shell face still outside the bound returns to its
    # approved position
    for i, f in enumerate(m['F']):
        if not shell[i]:
            continue
        nz = ops.newell(m['V'][f])
        if nz[2] <= lim_nz * np.linalg.norm(nz):
            continue
        bf = base['F'][m['ORIG'][i]]
        pn = ops.newell(base['V'][bf])
        if abs(pn[2]) < 0.3 * np.linalg.norm(pn):
            continue
        p0 = base['V'][bf[0]]
        for v in f:
            q = m['V'][v]
            zb = p0[2] - (pn[0] * (q[0] - p0[0]) + pn[1] * (q[1] - p0[1])) / pn[2]
            if abs(q[2] - zb) * C > limit and v < len(V_before):
                m['V'][v] = V_before[v]


def walk_delta(m, base, lim_nz=0.85):
    dz = []
    for i, f in enumerate(m['F']):
        if m['ORIG'][i] < 0:
            continue
        nz = ops.newell(m['V'][f])
        if nz[2] <= lim_nz * np.linalg.norm(nz):
            continue
        bf = base['F'][m['ORIG'][i]]
        pn = ops.newell(base['V'][bf])
        if abs(pn[2]) < 0.3 * np.linalg.norm(pn):
            continue
        p0 = base['V'][bf[0]]
        for v in f:
            q = m['V'][v]
            zb = p0[2] - (pn[0] * (q[0] - p0[0]) + pn[1] * (q[1] - p0[1])) / pn[2]
            dz.append(abs(q[2] - zb) * C)
    dz = np.array(dz)
    return {'max': float(dz.max()), 'p95': float(np.percentile(dz, 95)), 'median': float(np.median(dz)), 'limit': WALK_GAME,
            'within_bound': bool(dz.max() <= WALK_GAME + 1e-6)}


# ---------------------------------------------------------------- 053 re-topology
def owner_orig(m, assigned):
    t, o = v1.mesh_tris(m)
    face, _, _ = rasterize(project(m['V']), t, o)
    out = np.full(face.shape, -9, np.int64)
    ok = assigned & (face >= 0)
    f = face[ok]
    out[ok] = np.where(m['MAT'][f] == 1, m['ORIG'][f], -1)
    return out


def retopo_53(m, assigned, accept_extra):
    rep = {'slits_before': v2.steep_visible(m), 'folds_before': v2.folded_edges(m), 'slits_rebuilt': 0, 'slits_skipped': {}}
    own0 = owner_orig(m, assigned)
    scr = project(m['V'])
    for attempt in range(40):
        hits = v1.isolated_visibility(m)
        t, o = v1.mesh_tris(m)
        face, _, _ = rasterize(project(m['V']), t, o)
        nrm = np.array([ops.newell(m['V'][f]) for f in m['F']])
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None]
        steep = [i for i in np.nonzero((hits > 0) & ((nrm @ -VIEW) < 0.25))[0]
                 if m['MAT'][i] == 0 and i not in rep['slits_skipped']]
        if not steep:
            break
        s = steep[0]
        scr = project(m['V'])
        cen = lambda i: scr[m['F'][i], :2].mean(0)
        e2f = ops.edge_faces(m['F'])
        assigned_face = set(np.unique(face[assigned & (face >= 0)]))
        region = {s}
        frontier = [s]
        while frontier:
            i = frontier.pop()
            f = m['F'][i]
            for a, b in zip(f, np.roll(f, -1)):
                for j in e2f[(min(a, b), max(a, b))]:
                    if j in region or m['MAT'][j] != 0 or hits[j] == 0 or j in assigned_face:
                        continue
                    if np.linalg.norm(cen(j) - cen(s)) > 5.0:
                        continue
                    region.add(j)
                    frontier.append(j)
        if s in assigned_face:
            rep['slits_skipped'][s] = 'slit face owns assigned pixels'
            continue
        keep = [i for i in range(len(m['F'])) if i not in region]
        sub = [m['F'][i] for i in region]
        cyc = ops.boundary_cycles(sub, m['V'])
        if len(cyc) != 1:
            rep['slits_skipped'][s] = f'region boundary has {len(cyc)} cycles'
            continue
        loop = [a for a, b in cyc[0]]
        Q = [tuple(scr[v, :2]) for v in loop]
        tris = ops.ear_clip_2d(Q)
        if tris is None:
            rep['slits_skipped'][s] = 'screen boundary not simple'
            continue
        newF = []
        for a, b, c in tris:
            f = np.array([loop[a], loop[b], loop[c]])
            q = scr[f, :2]
            if (q[1, 0] - q[0, 0]) * (q[2, 1] - q[0, 1]) - (q[1, 1] - q[0, 1]) * (q[2, 0] - q[0, 0]) > 0:
                f = f[[0, 2, 1]]
            newF.append(f)
        trial = {'V': m['V'], 'F': [m['F'][i] for i in keep] + newF, 'UV': [m['UV'][i] for i in keep] + [np.zeros((3, 2))] * len(newF),
                 'MAT': np.concatenate([m['MAT'][keep], np.zeros(len(newF), int)]),
                 'ORIG': np.concatenate([m['ORIG'][keep], np.full(len(newF), BRIDGE)])}
        s0, f0 = v2.steep_visible(m), v2.folded_edges(m)
        s1, f1 = v2.steep_visible(trial), v2.folded_edges(trial)
        exact = bool(np.array_equal(own0, owner_orig(trial, assigned)))
        if s1 < s0 and f1 <= f0 and exact and accept_extra(trial):
            m.update(trial)
            rep['slits_rebuilt'] += 1
        else:
            rep['slits_skipped'][s] = f'rejected: slits {s0}->{s1}, folds {f0}->{f1}, assigned exact {exact}'
    rep['slits_after'] = v2.steep_visible(m)
    rep['folds_after'] = v2.folded_edges(m)
    rep['slits_skipped'] = {str(k): v for k, v in rep['slits_skipped'].items()}
    return rep


# ---------------------------------------------------------------- neighbour-wrapping heightfield
def collar(center, pts2, clearance, n):
    d = pts2 - center
    ang = np.arctan2(d[:, 1], d[:, 0])
    r = np.linalg.norm(d, axis=1)
    out = []
    for k in range(n):
        a = -np.pi + 2 * np.pi * (k + 0.5) / n
        da = np.abs((ang - a + np.pi) % (2 * np.pi) - np.pi)
        sel = da < np.pi / n * 1.5
        rr = (r[sel].max() if sel.any() else r.max()) + clearance
        out.append(center + rr * np.array([np.cos(a), np.sin(a)]))
    return np.array(out)


def wrap_mass(Bw, params, hidden_fn, tree, seed, nclouds, ntris, top_offset=0.0, extra_hidden=None):
    """v4 heightfield sampling; columns that contain a neighbour become collar-rimmed tubes."""
    if 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1]) < 0:
        Bw = Bw[::-1]
    # ring / flank widths exactly as v4 (smoothstep shoulder), via a dry run
    dry, rep0 = v4.hf_mass(Bw, params, hidden_fn, tree, seed, trim=False, top_offset=top_offset)
    surfV = dry['V']
    surf_faces = [f for f, sm in zip(dry['F'], dry['SMOOTH']) if sm]
    pts2 = surfV[np.unique(np.concatenate(surf_faces)), :]
    # neighbour columns intersecting the mass volume
    tubes = []
    zmax_mass = pts2[:, 2].max() + params['clearance']
    lo, hi = pts2[:, :2].min(0), pts2[:, :2].max(0)
    for key, cl in nclouds.items():
        sel = (cl[:, 0] > lo[0] - 2) & (cl[:, 0] < hi[0] + 2) & (cl[:, 1] > lo[1] - 2) & (cl[:, 1] < hi[1] + 2) & (cl[:, 2] < zmax_mass)
        if sel.sum() < 6:
            continue
        c = cl[sel]
        # mass height at those plan positions
        tri = Delaunay(pts2[:, :2])
        simp = tri.find_simplex(c[:, :2])
        inside = simp >= 0
        if not inside.any():
            continue
        T = tri.transform[simp[inside]]
        r = np.einsum('ijk,ik->ij', T[:, :2], c[inside, :2] - T[:, 2])
        wts = np.c_[r, 1 - r.sum(1)]
        hz = (pts2[tri.simplices[simp[inside]], 2] * wts).sum(1)
        conflict = c[inside][c[inside, 2] < hz + params['clearance']]
        if len(conflict) < 6:
            continue
        # cluster in plan (pieces may touch the mass at several places)
        from scipy.cluster.hierarchy import fcluster, linkage
        if len(conflict) > 4000:
            conflict = conflict[np.random.default_rng(0).choice(len(conflict), 4000, replace=False)]
        lab = fcluster(linkage(conflict[:, :2], 'single'), 2.5 * params['grid'], 'distance') if len(conflict) > 1 else np.ones(1, int)
        for l in np.unique(lab):
            cc = conflict[lab == l]
            if len(cc) < 4:
                continue
            ring = collar(cc[:, :2].mean(0), cc[:, :2], params['clearance'], params['collar_angles'])
            tubes.append({'neighbour': key, 'ring': ring})
    # rebuild sample set: drop points inside collars, add collar rings
    pts = pts2.copy()
    keep = np.ones(len(pts), bool)
    for t in tubes:
        keep &= ~MPath(t['ring']).contains_points(pts[:, :2], radius=-0.5)
    pts = pts[keep]
    ztree = cKDTree(pts[:, :2])
    rings3 = []
    for t in tubes:
        d, j = ztree.query(t['ring'], k=3)
        w = 1 / np.maximum(d, 1e-6)
        z = (pts[j, 2] * w).sum(1) / w.sum(1)
        rings3.append(np.c_[t['ring'], z])
    allp = np.vstack([pts] + rings3) if rings3 else pts
    tri = Delaunay(allp[:, :2]).simplices
    cen = allp[tri, :2].mean(1)
    sel = np.ones(len(tri), bool)
    # keep only triangles inside the dry-run surface footprint and outside every collar
    foot = MPath(dry['V'][[a for a, b in ops.boundary_cycles(surf_faces, surfV)[0]]][:, :2]) if ops.boundary_cycles(surf_faces, surfV) else None
    if foot is not None:
        sel &= foot.contains_points(cen, radius=1.0) | foot.contains_points(cen, radius=-1.0)
    for t in tubes:
        sel &= ~MPath(t['ring']).contains_points(cen)
    L = np.max([np.linalg.norm(allp[tri[:, a], :2] - allp[tri[:, b], :2], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 0)
    sel &= L < 4 * params['grid']
    tri = tri[sel]
    V = allp.copy()
    F = []
    for a, b, c in tri:
        if (V[b, 0] - V[a, 0]) * (V[c, 1] - V[a, 1]) - (V[b, 1] - V[a, 1]) * (V[c, 0] - V[a, 0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
    nsurf = len(F)
    # tube walls and caps
    cyc = ops.boundary_cycles(F, V)
    areas = [v4.poly_area(V[[a for a, b in cy]][:, :2]) for cy in cyc]
    outer = int(np.argmax(areas)) if cyc else -1
    walls = 0
    for ci_, cy in enumerate(cyc):
        vs = [a for a, b in cy]
        if ci_ == outer:
            V[vs, 2] = np.minimum(V[vs, 2], 0.0)
            poly = vs[::-1]
            tr = ops.ear_clip_2d([tuple(V[v][:2]) for v in poly])
            if tr is None:
                continue
            capT = np.array([[V[poly[a]], V[poly[b]], V[poly[c]]] for a, b, c in tr])
            lo_, hi_ = capT.reshape(-1, 3).min(0) - 1, capT.reshape(-1, 3).max(0) + 1
            nt = ntris[(ntris.max(1) >= lo_).all(1) & (ntris.min(1) <= hi_).all(1)]
            bad = set(i for i, _ in ops.tri_tri_pairs(capT, nt)) if len(nt) else set()
            for k, (a, b, c) in enumerate(tr):
                if k not in bad:
                    F.append(np.array([poly[a], poly[b], poly[c]]))
            continue
        # tube: vertical wall from the collar rim down to the ground (open at z = 0, on the terrain)
        uv_ = sorted({a for a, b in cy} | {b for a, b in cy})
        bid = {v: len(V) + k for k, v in enumerate(uv_)}
        V = np.vstack([V, np.c_[V[uv_, :2], np.zeros(len(uv_))]])
        for a, b in cy:
            F.append(np.array([b, a, bid[a]]))
            F.append(np.array([b, bid[a], bid[b]]))
        walls += 1
    # largest connected piece only
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    rows, cols = [], []
    for f in F:
        rows += [f[0], f[1]]; cols += [f[1], f[2]]
    _, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(len(V), len(V))), directed=False)
    big = np.bincount(lab[np.concatenate(F)]).argmax()
    keepF = [i for i, f in enumerate(F) if lab[f[0]] == big]
    dropped = len(F) - len(keepF)
    smooth = np.array([i < nsurf for i in keepF], bool)
    F = [F[i] for i in keepF]
    mesh = {'V': V, 'F': F, 'UV': [np.zeros((3, 2)) for _ in F], 'MAT': np.full(len(F), PROVISIONAL),
            'ORIG': np.full(len(F), CLOSURE), 'SMOOTH': smooth}
    rep = dict(rep0)
    rep.update({'collar_tubes': len(tubes), 'tube_walls': walls, 'tube_neighbours': sorted({t['neighbour'] for t in tubes}),
                'faces_dropped_outside_main_piece': dropped, 'signed_volume_note': 'tubes open at z = 0 on the terrain'})
    return mesh, rep


def push_behind(mesh, ex_depth, assigned, iters=40):
    """Uncapped face-level recession of inferred faces that are first hit on assigned pixels."""
    bt, bo = v1.mesh_tris(mesh)
    for it in range(iters):
        f_id, bdep, _ = rasterize(project(mesh['V']), bt, bo)
        bad = assigned & (f_id >= 0) & np.isfinite(ex_depth) & (bdep < ex_depth + 0.5)
        if not bad.any():
            return it
        need = {}
        for y, x in zip(*np.nonzero(bad)):
            fi = f_id[y, x]
            need[fi] = max(need.get(fi, 0.0), ex_depth[y, x] - bdep[y, x] + 1.5)
        for fi, g in need.items():
            for v in mesh['F'][fi]:
                p = mesh['V'][v] + VIEW * g
                if p[2] < 0:
                    p = np.array([p[0], (p @ VIEW) / C, 0.0])
                mesh['V'][v] = p
    return iters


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
    nclouds = {k: v2.dense_cloud(t) for k, t in neigh.items()}
    tree = cKDTree(np.concatenate(list(nclouds.values())))
    ntris = np.concatenate(list(neigh.values()))
    new, reports, smooth_masks = {}, {}, {}
    shells = {}
    BP = dict(v4.BANK_PARAMS)
    BP.pop('global_depth_clamp', None)
    for n in ['Candidate bank 52', 'Candidate bank 54']:
        hits = v1.isolated_visibility(base[n])
        frozen = v2.frozen_near(base[n], tree, 3.0)
        D = v1.hidden_skirt_component(base[n], hits) & ~frozen
        D = v1.protect_strands(base[n], D)
        prm = dict(BP, **v1.BANK_OVERRIDES.get(n, {}))
        shells[n], reports[n] = v1.revise_bank(n, base[n], hits > 0, D, prm, v1.flat_tiles(n, base[n], layout, atlas), shade, frozen=frozen)
        reports[n]['V_before'] = None
        shells[n]['V_before'] = v1.LAST_V_BEFORE[n].copy()
    sh = shells['Candidate bank 52']
    Vb52 = sh.pop('V_before')
    mb, reports['Candidate bank 52']['closure'] = v1.build_closure(sh, dict(BP))
    m0, _ = v1.build_closure(sh, dict(BP, batter_scale=0.0))
    closure_only = np.zeros(len(mb['V']), bool)
    closure_only[len(sh['V']):] = True
    appr = v2.overlap_counts(base['Candidate bank 52'], neigh, list(neigh))
    targets = {k: v[0] for k, v in appr.items()}
    m52, reports['Candidate bank 52']['closure_retraction'] = v2.retract_alpha(mb, m0, closure_only, neigh, targets)
    v2.retract_inward(m52, closure_only, neigh, targets)
    new['Candidate bank 52'] = m52
    # 053
    m53 = {k: (v.copy() if isinstance(v, np.ndarray) else list(v)) for k, v in base['Candidate bank 53'].items()}
    keys53 = ['group-000|building-005', 'group-055|building-055']
    a53 = v2.overlap_counts(base['Candidate bank 53'], neigh, keys53)
    reports['Candidate bank 53'] = retopo_53(m53, assigned, lambda m: all(v2.overlap_counts(m, neigh, keys53)[k][0] <= a53[k][0] for k in keys53))
    new['Candidate bank 53'] = m53
    # 054 body
    s54 = shells['Candidate bank 54']
    s54.pop('V_before')
    d54 = json.loads((lib / '3d-assets/croisement03/croisement03-group-054/asset.json').read_text())
    scene = json.loads((lib / 'scenes/croisement03.rhlos-map.json').read_text())
    t54 = next(p['transform'] for p in scene['placements'] if p['assets'][0] == 'croisement03-group-054')
    walk = d54['gameplay']['surfaces'][0]
    Bw54 = np.array([[t54['dx'] + x, -(t54['dy'] + y) / S, max(h, 0.0) / C] for (x, y), h in zip(walk['polygon'], walk['height'])])
    others = [new['Candidate bank 52'], new['Candidate bank 53']] + [base[c] for c in CONTEXT]
    cover = minimum_filter(v1.depth_map(others + [s54], list(neigh.values())), size=3)

    def hidden_any(q):
        pr = project(q)
        px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
        py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
        d = cover[py, px]
        return np.isfinite(d) & (pr[:, 2] > d + 1.0)

    body, rb = wrap_mass(Bw54, dict(HF, w_hidden=0.6, w_visible=0.0, w_min=0.5, noise_amp=0.18, strata_amp=1.2), hidden_any, tree, 54,
                         nclouds, ntris, top_offset=6.0)
    body.pop('SMOOTH')
    # pull every visible body vertex behind the covering surface; below-ground ones move back flat
    pr = project(body['V'])
    px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
    py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
    d = cover[py, px]
    vis = ~(np.isfinite(d) & (pr[:, 2] > d + 1.0))
    centre = body['V'][:, :2].mean(0)
    for it in range(30):
        if not vis.any():
            break
        idx = np.nonzero(vis)[0]
        body['V'][idx, :2] += (centre - body['V'][idx, :2]) * 0.15
        body['V'][idx, 2] *= 0.9
        pr = project(body['V'][idx])
        px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
        py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
        dd = cover[py, px]
        vis[idx] = ~(np.isfinite(dd) & (pr[:, 2] > dd + 1.0))
    rb['vertices_still_visible_in_original_camera'] = int(vis.sum())
    body['V'][:, 2] = np.maximum(body['V'][:, 2], 0.0)
    # face-level pass: any body triangle that would be the first hit on an assigned pixel recedes
    # (uncapped) behind the exact stone; vertices that would go below ground slide back flat
    ex_depth = v2.assigned_exact_depth(others + [s54], assigned)
    bt, bo = v1.mesh_tris(body)
    for it in range(40):
        f_id, bdep, _ = rasterize(project(body['V']), bt, bo)
        bad = assigned & (f_id >= 0) & np.isfinite(ex_depth) & (bdep < ex_depth + 0.5)
        if not bad.any():
            break
        need = {}
        for y, x in zip(*np.nonzero(bad)):
            fi = f_id[y, x]
            need[fi] = max(need.get(fi, 0.0), ex_depth[y, x] - bdep[y, x] + 1.5)
        for fi, g in need.items():
            for v in body['F'][fi]:
                p = body['V'][v] + VIEW * g
                if p[2] < 0:
                    dep = p @ VIEW
                    p = np.array([p[0], dep / C, 0.0])
                body['V'][v] = p
    rb['face_pass_iterations'] = it
    nv = len(s54['V'])
    new['Candidate bank 54'] = {'V': np.vstack([s54['V'], body['V']]), 'F': list(s54['F']) + [f + nv for f in body['F']],
                                'UV': list(s54['UV']) + body['UV'], 'MAT': np.concatenate([s54['MAT'], np.zeros(len(body['F']), int)]),
                                'ORIG': np.concatenate([s54['ORIG'], body['ORIG']])}
    reports['Candidate bank 54']['body'] = rb
    # 094-097
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {}
    for i, n in enumerate(CONTEXT):
        Bw, _ = v4.descriptor_Bw(pts[n], HF)
        first[n] = v4.hf_mass(Bw, HF, None, tree, 90 + i)[0]
        first[n].pop('SMOOTH')
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT if c != n]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        Bw, moved = v4.descriptor_Bw(pts[n], HF)
        mesh, rep = wrap_mass(Bw, HF, hide, tree, 90 + i, nclouds, ntris)
        smooth_masks[n] = mesh.pop('SMOOTH')
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(mesh, neigh, list(neigh))
        rep['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
        rep.update({'descriptor_obstacle': v1.CONTEXT_OBSTACLES[n], 'out_of_map_vertices': moved,
                    'descriptor_footprint_changed': False,
                    'material': 'provisional neutral stone (appearance pending, separate scope)'})
        rep['face_recession_iterations'] = push_behind(mesh, v2.assigned_exact_depth([new[b] for b in BANKS], assigned), assigned)
        new[n], reports[n] = mesh, rep
    ordered = {n: new[n] for n in ALL}
    # exact-pixel repair: shell vertices of 052/053/054 never move (closure/body/context only)
    for n in BANKS:
        m = ordered[n]
        # protected: exact-source vertices (never moved by repair anyway) and walk-top vertices
        shellv = np.zeros(len(m['V']), bool)
        for i, f in enumerate(m['F']):
            if m['ORIG'][i] >= 0 or m['ORIG'][i] == BRIDGE:
                nz = ops.newell(m['V'][f])
                if m['MAT'][i] == 1 or nz[2] > 0.85 * np.linalg.norm(nz):
                    shellv[f] = True
        m['_protect'] = shellv
    reports['visibility_repair'] = repair_protected(ordered, assigned)
    # 052 walk bound LAST
    co = np.zeros(len(ordered['Candidate bank 52']['V']), bool)
    co[len(sh['V']):] = True
    reports['Candidate bank 52']['closure_inward_retraction_after_repair'] = v2.retract_inward(ordered['Candidate bank 52'], co, neigh, targets)
    walk_bound(ordered['Candidate bank 52'], base['Candidate bank 52'], Vb52)
    reports['Candidate bank 52']['walk_top_height_delta_game_units'] = walk_delta(ordered['Candidate bank 52'], base['Candidate bank 52'])
    for n in BANKS:
        ordered[n].pop('_protect')
    new = ordered
    for n in BANKS:
        a = v2.overlap_counts(base[n], neigh, list(neigh))
        c = v2.overlap_counts(new[n], neigh, list(neigh))
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in neigh if a[k][0] or c[k][0]}
        reports[n].pop('V_before', None)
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
            if n == 'Candidate bank 53':
                smooth = np.array([o == BRIDGE for o in m['ORIG']], bool)
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=smooth)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v5', 'decisions': 'user-decisions-oct22-v2.json', 'heightfield_params': HF,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: v for k, v in r.items() if k in ('neighbour_overlap_pairs', 'walk_top_height_delta_game_units', 'slits_before',
                                                              'slits_after', 'slits_rebuilt', 'body', 'collar_tubes', 'faces_dropped_outside_main_piece',
                                                              'unresolved')}
                      for n, r in reports.items() if isinstance(r, dict)}, indent=1, default=float))


def repair_protected(ordered, assigned, rounds=20, margin=0.75, cap=12.0):
    """Like the v1 repair, but vertices flagged '_protect' (bank shells) never move."""
    names = list(ordered)
    total = {}
    rep = {'iterations': 0, 'violations': []}
    for it in range(rounds):
        scr, T, own, obj = [], [], [], []
        vo = 0
        for gi, n in enumerate(names):
            t, o = v1.mesh_tris(ordered[n])
            scr.append(project(ordered[n]['V'])); T.append(t + vo); own.append(o); obj.append(np.full(len(t), gi))
            vo += len(ordered[n]['V'])
        T = np.concatenate(T); own = np.concatenate(own); obj = np.concatenate(obj)
        P = np.concatenate(scr)
        tid, depth, _ = rasterize(P, T, np.arange(len(T)))
        is_tile = np.array([ordered[names[obj[k]]]['MAT'][own[k]] == 1 for k in range(len(T))])
        _, tdepth, _ = rasterize(P, T[is_tile], np.nonzero(is_tile)[0])
        hit = np.where(tid >= 0, tid, 0)
        bad = (tid >= 0) & assigned & np.isfinite(tdepth) & ~is_tile[hit]
        ys, xs = np.nonzero(bad)
        rep['violations'].append(int(len(ys)))
        rep['iterations'] = it
        if not len(ys):
            break
        moved = 0
        for y, x in zip(ys, xs):
            k = hit[y, x]
            n = names[obj[k]]
            m = ordered[n]
            gap = min(tdepth[y, x] - depth[y, x] + margin, 6.0)
            prot = m.get('_protect')
            for v in m['F'][own[k]]:
                if prot is not None and prot[v]:
                    continue
                key = (n, int(v))
                done = total.get(key, 0.0)
                if done >= cap:
                    continue
                g = min(gap, cap - done)
                p = m['V'][v] + VIEW * g
                if p[2] < 0:
                    continue
                m['V'][v] = p
                total[key] = done + g
                moved += 1
        if moved == 0:
            rep['unresolved'] = int(len(ys))
            break
    else:
        rep['unresolved'] = rep['violations'][-1]
    return rep


if __name__ == '__main__':
    main(*sys.argv[1:3])

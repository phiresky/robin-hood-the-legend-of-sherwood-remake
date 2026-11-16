"""Croisement03 bank geometry revision candidates (pure numpy/scipy; Blender only writes/renders later).

Usage: python3 revise_bank_geometry_oct21.py <revision dir> <stage dir (must not exist)>

Bank groups 052/053/054 (approved exact-source shell kept byte-exact):
  * every exact-source atlas face keeps its vertex positions, corner order and UVs;
  * native-visible unclassified faces are refined and their free vertices move ONLY along the
    source view ray (native footprint and projection UVs invariant). The new depth minimises the
    screen-space bilaplacian with the exact-source shell as boundary (continuation of the
    source-derived relief, no new detail), with stronger horizontal coupling so the strata relief
    of the exact-source shell continues horizontally behind the foliage;
  * the hidden vertical skirt/bottom component is removed and replaced by a rounded, battered
    rock closure that descends from the remaining rim to the ground plane (z = 0) behind the
    native shell and is capped below.
Groups 094-097 (retained context boxes, no exact-source pixels) are rebuilt by
build_context_mass from their descriptor top polygons (exact per-vertex top heights) with rounded
shoulders, flanks hidden behind the native silhouette, and out-of-map continuation past x = 0.
"""
import sys, json, hashlib
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load, triangulate, rasterize
import bank_mesh_ops_oct21 as ops

BANKS = ['Candidate bank 52', 'Candidate bank 53', 'Candidate bank 54']
CONTEXT = ['building-094.001', 'building-095.001', 'building-096.001', 'building-097.001']
ALL = BANKS + CONTEXT
CLOSURE = -2
LAST_V_BEFORE = {}  # pre-relaxation positions per bank (read by later revisions)


def mesh_tris(mesh):
    T, own = [], []
    for i, f in enumerate(mesh['F']):
        for k in range(1, len(f) - 1):
            T.append((f[0], f[k], f[k + 1]))
            own.append(i)
    return np.array(T, np.int64), np.array(own, np.int64)


def native_raster(meshes, extra=()):
    """meshes: dict name -> mesh. Returns (face map as (obj index, face) packed, depth)."""
    scr, T, own = [], [], []
    vo = fo = 0
    keys = list(meshes)
    base = {}
    for k in keys:
        m = meshes[k]
        t, o = mesh_tris(m)
        scr.append(project(m['V']))
        T.append(t + vo)
        own.append(o + fo)
        base[k] = fo
        vo += len(m['V'])
        fo += len(m['F'])
    for label, tri in extra:
        n = len(tri)
        scr.append(project(tri.reshape(-1, 3)))
        T.append(np.arange(n * 3).reshape(-1, 3) + vo)
        own.append(np.full(n, -10 - len(base), np.int64) * 0 + fo)
        base[label] = fo
        vo += n * 3
        fo += 1
    face, depth, _ = rasterize(np.concatenate(scr), np.concatenate(T), np.concatenate(own))
    return face, depth, base


def revise_bank(name, mesh, visible, rim_skirt, params, sparse_tiles=(), shade=None, frozen=None):
    """sparse_tiles: approved-worker face ids of large flat exact-source facets (> 40 source px;
    the small dense facets of the earlier relief stay fixed as anchors). They are refined and
    moved along the view ray like unclassified faces: every sub-face keeps the parent's tile
    rectangle and projection UVs, so each assigned pixel keeps its footprint and UV exactly."""
    report = {}
    sparse = np.zeros(len(mesh['F']), bool)
    sparse[list(sparse_tiles)] = True
    if frozen is not None:
        # faces kept exactly as approved (e.g. touching neighbour models): never refined or moved
        sparse &= ~frozen
    # 1. remove the hidden skirt/bottom component
    keep = ~rim_skirt
    m = ops.subset(mesh, keep)
    report['removed_hidden_skirt_bottom_faces'] = int(rim_skirt.sum())
    vis = visible[keep]
    # 2. triangulate native-visible unclassified ngons
    sp = sparse[keep]
    tri_sel = ((m['MAT'] == 0) | sp) & vis
    if frozen is not None:
        tri_sel &= ~frozen[keep]
    m = ops.triangulate_faces(m, tri_sel)
    vis = np.isin(m['ORIG'], mesh['ORIG'][visible]) & ((m['MAT'] == 0) | np.isin(m['ORIG'], np.nonzero(sparse)[0]))
    if frozen is not None:
        vis &= ~np.isin(m['ORIG'], np.nonzero(frozen)[0])
    report['large_flat_exact_source_faces_relaxed'] = int(sparse.sum())
    # 3. refine visible unclassified faces
    region = vis & np.array([len(f) == 3 for f in m['F']])
    m, region = ops.refine(m, region, params['max_edge'])
    # 4. free vertices = vertices only used by region faces, not on ground
    nV = len(m['V'])
    used_other = np.zeros(nV, bool)
    used_reg = np.zeros(nV, bool)
    for i, f in enumerate(m['F']):
        (used_reg if region[i] else used_other)[f] = True
    free = used_reg & ~used_other & (m['V'][:, 2] > params['ground_fixed_z'])
    # walkable tops (descriptor walk surfaces): vertices of up-facing faces may only move a little
    walk_top = np.zeros(nV, bool)
    for i, f in enumerate(m['F']):
        if region[i] and len(f) >= 3:
            nz = ops.newell(m['V'][f])
            if nz[2] > params['walk_normal_z'] * np.linalg.norm(nz):
                walk_top[f] = True
    if params['walk_depth_clamp'] <= 0:
        free &= ~walk_top
    on_boundary = np.zeros(nV, bool)
    for e, fs in ops.edge_faces(m['F']).items():
        if len(fs) == 1:
            on_boundary[list(e)] = True
    free &= ~on_boundary
    # hidden-rim vertices of the region (shared with removed skirt) are free too: the closure is built after
    report['refined_region_faces'] = int(region.sum())
    report['free_vertices'] = int(free.sum())
    scr = project(m['V'])
    V_before = m['V'].copy()
    LAST_V_BEFORE[name] = V_before
    # Laplacian over front-facing (source-camera) faces only, so hidden layers never couple
    faces_for_lap = []
    complete = np.ones(nV, bool)
    for i, f in enumerate(m['F']):
        q = scr[f, :2]
        a2 = sum(q[k, 0] * q[(k + 1) % len(q), 1] - q[(k + 1) % len(q), 0] * q[k, 1] for k in range(len(q)))
        if a2 < -0.1:
            faces_for_lap.append(i)
        else:
            complete[f] = False
    free &= complete
    hint = conf = None
    if shade is not None:
        pr = project(m['V'])
        px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
        py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
        hint, conf = shade[0][py, px], shade[1][py, px]
        report['shading_hint'] = {'free_vertices_with_evidence': int((conf[free] > 0.5).sum()),
                                  'abs_offset_mean': float(np.abs(hint[free & (conf > 0.5)]).mean()) if (free & (conf > 0.5)).any() else 0.0}
    # forward bulges beyond max_toward are pinned at the limit and the membrane re-solved, so the
    # limit is met smoothly instead of by a crease
    pinned = np.zeros(nV, bool)
    for _ in range(4):
        sol = ops.biharmonic_depth(m, faces_for_lap, free & ~pinned, row_ok=complete, aniso=params['aniso'],
                                   hint=hint, hint_conf=conf, hint_w=params['shade_w'])
        over = free & ~pinned & (((sol - V_before) @ VIEW) < -params['max_toward'])
        if not over.any():
            break
        pinned |= over
        m['V'][over] = V_before[over] - params['max_toward'] * VIEW
    m['V'] = sol
    report['vertices_pinned_at_forward_limit'] = int(pinned.sum())
    dd0 = (m['V'] - V_before) @ VIEW
    # never bulge far towards the camera: forward growth would overhang walk surfaces in front
    # (the bank-54 ramp) and the descriptor footprint; receding is unrestricted
    fwd = dd0 < -params['max_toward']
    m['V'][fwd] = V_before[fwd] - params['max_toward'] * VIEW
    report['vertices_forward_clamped'] = int(fwd.sum())
    dd0 = (m['V'] - V_before) @ VIEW
    clamp = walk_top & (np.abs(dd0) > params['walk_depth_clamp'])
    m['V'][clamp] = V_before[clamp] + (np.clip(dd0[clamp], -params['walk_depth_clamp'], params['walk_depth_clamp']))[:, None] * VIEW
    report['walk_top_vertices_clamped'] = int(clamp.sum())
    if params.get('global_depth_clamp'):
        # every relaxed vertex limited to the walk tolerance (bounded gameplay delta everywhere)
        g = params['global_depth_clamp']
        dd1 = (m['V'] - V_before) @ VIEW
        gc = np.abs(dd1) > g
        m['V'][gc] = V_before[gc] + np.clip(dd1[gc], -g, g)[:, None] * VIEW
        report['vertices_clamped_to_global_tolerance'] = int(gc.sum())
    below = m['V'][:, 2] < params['ground_z']
    if below.any():
        t = (params['ground_z'] - m['V'][below, 2]) / S
        m['V'][below] = m['V'][below] - t[:, None] * VIEW
    report['relaxed_vertices_lifted_to_ground'] = int(below.sum())
    dd = (m['V'] - V_before) @ VIEW
    report['depth_change'] = {'max_toward_camera': float(-dd.min()), 'max_away': float(dd.max()),
                              'mean_abs_free': float(np.abs(dd[free]).mean()) if free.any() else 0.0}
    return m, report


def _interp_cycle(t, P, u):
    """Periodic linear interpolation of cycle samples P at params t (in [0,1)) to params u."""
    tt = np.concatenate([t - 1, t, t + 1])
    PP = np.concatenate([P, P, P])
    return np.stack([np.interp(u, tt, PP[:, k]) for k in range(P.shape[1])], 1)


def build_closure(m, params, hidden_fn=None, other_depth=None, clear_pts=None, clear_tree=None):
    """Close every open boundary cycle with a rounded rock closure down to the ground plane.

    Large cycles: the exact rim is zipped to a resampled, arc-length smoothed shoulder ring; the
    remaining rings follow one smooth profile (slope phi0 -> phi1 below horizontal) with a
    rear-only batter, so the closure stays inside the source-camera shadow of the shell.
    Rings end on z = ground and are capped by an ear-clipped bottom. Small cycles are fanned.
    """
    V = [*m['V']]
    F, UV, MAT, ORIG = list(m['F']), list(m['UV']), list(m['MAT']), list(m['ORIG'])
    cycles = ops.boundary_cycles(F, m['V'])
    e2f = ops.edge_faces(F)
    rep = {'cycles': [len(c) for c in cycles], 'small_holes_filled': 0, 'rings': params['rings']}
    K = params['rings']
    phi0, phi1 = np.radians(params['phi0']), np.radians(params['phi1'])
    ss = np.linspace(0, 1, K + 1)
    phis = phi0 + (phi1 - phi0) * ss
    ds = np.diff(ss)
    o = np.concatenate([[0], np.cumsum(np.cos((phis[1:] + phis[:-1]) / 2) * ds)])
    h = np.concatenate([[0], np.cumsum(np.sin((phis[1:] + phis[:-1]) / 2) * ds)])
    o, h = o / h[-1], h / h[-1]
    cap_faces = 0

    def add(poly):
        # triangles only: non-planar quads would be split differently by other renderers
        u = []
        for x in poly:
            if x not in u:
                u.append(x)
        for k in range(1, len(u) - 1):
            F.append(np.array([u[0], u[k], u[k + 1]])); UV.append(np.zeros((3, 2))); MAT.append(0); ORIG.append(CLOSURE)

    for cyc in cycles:
        verts = [a for a, b in cyc]
        n = len(verts)
        R = np.array([V[v] for v in verts])
        if n < params['small_hole'] or np.ptp(R[:, 2]) + R[:, 2].min() < params['min_drop']:
            c = R.mean(0)
            ci = len(V)
            V.append(c)
            for a, b in cyc:
                add([b, a, ci])
            rep['small_holes_filled'] += 1
            continue
        seg = np.linalg.norm(np.diff(np.vstack([R, R[:1]]), axis=0), axis=1)
        L = seg.sum()
        t = np.concatenate([[0], np.cumsum(seg)[:-1]]) / L
        mcount = max(24, int(L / params['spacing']))
        u = (np.arange(mcount) + 0.5) / mcount
        sig = params['sigma'] / L * mcount  # in samples of the uniform ring
        Ru = _interp_cycle(t, R, u)
        Su = ops.smooth_cycle(Ru, sig)
        # outward plan normal of the smoothed ring (orientation from adjacent faces)
        tang = np.roll(Su[:, :2], -1, 0) - np.roll(Su[:, :2], 1, 0)
        nrm = np.stack([tang[:, 1], -tang[:, 0]], 1)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
        votes = 0.0
        for i, (a, b) in enumerate(cyc):
            fs = e2f[(min(a, b), max(a, b))]
            fc = np.mean([V[v] for v in F[fs[0]]], 0)[:2]
            mid = ((V[a] + V[b]) / 2)[:2]
            j = int(((t[i] + seg[i] / (2 * L)) % 1) * mcount) % mcount
            votes += np.sign(nrm[j] @ (mid - fc)) * seg[i]
        if votes < 0:
            nrm = -nrm
        nrm = ops.smooth_cycle(nrm, sig)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
        back = np.clip(nrm[:, 1], 0, 1) ** 0.7 * params['batter_scale']
        Hz = np.maximum(Su[:, 2] - params['ground_z'], 0)
        if clear_pts is not None and len(clear_pts):
            # keep the battered base clear of neighbour scenery behind (e.g. tree trunks)
            want = Hz * o[-1] * back
            for j in np.nonzero(want > 0)[0]:
                c = clear_pts[(np.abs(clear_pts[:, 0] - Su[j, 0]) < params['clearance'] + 2) &
                              (clear_pts[:, 1] > Su[j, 1] - 1) & (clear_pts[:, 2] < Su[j, 2])]
                if len(c):
                    room = max(0.0, c[:, 1].min() - Su[j, 1] - params['clearance'])
                    if want[j] > room:
                        back[j] *= room / want[j]
            back = np.minimum(back, ops.smooth_cycle(back[:, None], 3.0)[:, 0])
        # later rounds: batter in every direction (dir_xy = outward normal) with seeded noise
        all_dir = params.get('all_dir', False)
        dir_xy = nrm if all_dir else np.c_[np.zeros(mcount), np.ones(mcount)]
        if all_dir:
            back = np.full(mcount, params['batter_scale'], float)
        if params.get('noise_seed') is not None:
            rng = np.random.default_rng(params['noise_seed'])
            u0 = np.arange(mcount) / mcount
            nz = sum(np.sin(2 * np.pi * (f * u0 + rng.random())) / f ** 0.6 for f in (3, 7, 15, 31))
            back = back * (1 + 0.35 * nz / np.abs(nz).max())
        if clear_tree is not None:
            tree, pts = clear_tree
            for _ in range(6):
                worst = np.zeros(mcount, bool)
                for k in range(1, K + 1):
                    zk = Su[:, 2] - Hz * h[k]
                    q = np.c_[Su[:, :2] + dir_xy * (Hz * o[k] * back)[:, None], zk]
                    d, _ = tree.query(q)
                    worst |= d < params['clearance']
                if not worst.any():
                    break
                back = np.where(worst, back * 0.5, back)
                back = np.minimum(back, ops.smooth_cycle(back[:, None], 2.0)[:, 0])
            rep['clearance_limited_samples'] = rep.get('clearance_limited_samples', 0) + int((back < 0.99 * params['batter_scale']).sum())

        # view-ray extent: to the ground, or just past the next surface behind (other groups)
        t_ground = Hz / S
        t_end = t_ground.copy()
        if other_depth is not None:
            pr = project(Su)
            px = np.clip(np.floor(pr[:, 0]).astype(int), 0, W - 1)
            py = np.clip(np.floor(pr[:, 1]).astype(int), 0, H - 1)
            d_o = other_depth[py, px]
            behind = np.isfinite(d_o) & (d_o > pr[:, 2])
            t_end = np.where(behind, np.minimum(t_ground, d_o - pr[:, 2] + params['embed']), t_ground)

        def drop(k, wv):
            # rounded battered drop, blended (wv) with a drop along the source view ray that ends
            # on the ground or embedded in the surface behind
            z = Su[:, 2] - Hz * h[k] if k < K else np.full(mcount, params['ground_z'])
            a = np.c_[Su[:, :2] + dir_xy * (Hz * o[k] * back)[:, None], z]
            b = Su + (t_end * h[k])[:, None] * VIEW
            # a view-ray drop is edge-on to the source camera: tuck it a fraction of a pixel inside
            # the shell footprint so grazing rays at the silhouette never prefer it
            b[:, :2] -= nrm * params['view_inset']
            return a * (1 - wv[:, None]) + b * wv[:, None]

        wv = np.zeros(mcount)
        if hidden_fn is not None:
            vis = np.zeros(mcount, bool)
            for k in range(1, K + 1):
                vis |= ~hidden_fn(drop(k, wv))
            vis = np.maximum.reduce([np.roll(vis, q) for q in range(-2, 3)])
            wv = ops.smooth_cycle(vis[:, None].astype(float), params['sigma'] / L * mcount * 0.5)[:, 0]
            wv = np.clip(wv * 1.5, 0, 1)
            rep.setdefault('view_ray_samples', 0)
            rep['view_ray_samples'] += int(vis.sum())
            rep.setdefault('ring_samples', 0)
            rep['ring_samples'] += mcount
        rings = []
        for k in range(1, K + 1):
            pk = drop(k, wv)
            ids = list(range(len(V), len(V) + mcount))
            V.extend(pk)
            rings.append(ids)
        # zipper: rim (params t, half-edges a->b) to ring 1 (params u); closure winding is b->a on top
        rim_t = list(t) + [1.0]
        rim_v = list(verts) + [verts[0]]
        r1 = rings[0]
        ring_u = list(u - u[0]) + [1.0]
        ring_v = list(r1) + [r1[0]]
        i = j = 0
        while i < n or j < mcount:
            adv_rim = j >= mcount or (i < n and rim_t[i + 1] <= ring_u[j + 1])
            if adv_rim:
                add([rim_v[i + 1], rim_v[i], ring_v[j]])
                i += 1
            else:
                add([rim_v[i], ring_v[j], ring_v[j + 1]])
                j += 1
        for k in range(1, K):
            top, bot = rings[k - 1], rings[k]
            for jj in range(mcount):
                q = (jj + 1) % mcount
                add([top[q], top[jj], bot[jj], bot[q]])
        base = rings[-1]
        poly = base[::-1]
        Q = [tuple(V[v][:2]) for v in poly]
        tris = ops.ear_clip_2d(Q)
        if tris is None:
            rep['cap_fallback_fan'] = rep.get('cap_fallback_fan', 0) + 1
            c = np.mean([V[v] for v in poly], 0)
            c[2] = params['ground_z']
            ci = len(V)
            V.append(c)
            for q in range(len(poly)):
                add([poly[q], poly[(q + 1) % len(poly)], ci])
                cap_faces += 1
        else:
            for tr in tris:
                add([poly[tr[0]], poly[tr[1]], poly[tr[2]]])
                cap_faces += 1
    rep['cap_faces'] = cap_faces
    out = {'V': np.array(V), 'F': F, 'UV': UV, 'MAT': np.array(MAT), 'ORIG': np.array(ORIG)}
    return out, rep


def signed_volume(mesh):
    T, _ = mesh_tris(mesh)
    V = mesh['V']
    return float(np.einsum('ij,ij->i', V[T[:, 0]], np.cross(V[T[:, 1]], V[T[:, 2]])).sum() / 6)


def isolated_visibility(mesh):
    """Per-polygon count of source-camera first hits with the object rendered alone."""
    t, o = mesh_tris(mesh)
    face, _, _ = rasterize(project(mesh['V']), t, o)
    return np.bincount(face[face >= 0], minlength=len(mesh['F']))


def hidden_skirt_component(mesh, hits):
    """Hidden (isolated) unclassified steep/downward faces connected to the ground ring."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nf = len(mesh['F'])
    t, o = mesh_tris(mesh)
    V = mesh['V']
    nr = np.cross(V[t[:, 1]] - V[t[:, 0]], V[t[:, 2]] - V[t[:, 0]])
    pn = np.zeros((nf, 3))
    np.add.at(pn, o, nr)
    pn /= np.maximum(np.linalg.norm(pn, axis=1), 1e-30)[:, None]
    Hm = (mesh['MAT'] == 0) & (hits == 0) & ((np.abs(pn[:, 2]) < 0.3) | (pn[:, 2] < -0.3))
    rows, cols = [], []
    for e, fs in ops.edge_faces(mesh['F']).items():
        hs = [f for f in fs if Hm[f]]
        for i in range(len(hs) - 1):
            rows.append(hs[i]); cols.append(hs[i + 1])
    A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nf, nf))
    _, lab = connected_components(A, directed=False)
    base = np.array([Hm[f] and V[mesh['F'][f], 2].min() < 0.5 for f in range(nf)])
    D = np.isin(lab, np.unique(lab[base])) & Hm
    return protect_strands(mesh, D)


def protect_strands(mesh, D):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nf = len(mesh['F'])
    V = mesh['V']
    D = D.copy()
    # never strand shell fragments: give back removed faces around kept pieces that would no
    # longer connect to the main shell or the ground
    v2f = [[] for _ in range(len(V))]
    for i, f in enumerate(mesh['F']):
        for v in f:
            v2f[v].append(i)
    for _ in range(60):
        keep = np.nonzero(~D)[0]
        r2, c2 = [], []
        for v, fs in enumerate(v2f):
            ks = [f for f in fs if not D[f]]
            for a in ks[1:]:
                r2.append(ks[0]); c2.append(a)
        A2 = coo_matrix((np.ones(len(r2)), (r2, c2)), shape=(nf, nf))
        _, lab2 = connected_components(A2, directed=False)
        sizes = np.bincount(lab2[keep])
        main = np.argmax(sizes)
        grounded = set(lab2[f] for f in keep if V[mesh['F'][f], 2].min() < 0.5)
        stranded = [f for f in keep if lab2[f] != main and lab2[f] not in grounded]
        if not stranded:
            break
        give = set()
        for f in stranded:
            for v in mesh['F'][f]:
                give.update(g for g in v2f[v] if D[g])
        if not give:
            break
        D[list(give)] = False
    return D


def _resample_closed(P, spacing):
    seg = np.linalg.norm(np.diff(np.vstack([P, P[:1]]), axis=0)[:, :2], axis=1)
    L = seg.sum()
    t = np.concatenate([[0], np.cumsum(seg)[:-1]]) / L
    m = max(12, int(L / spacing))
    return _interp_cycle(t, P, np.arange(m) / m)


def _mass_rings(ring, out, zt, r, back, params, zfun):
    n = len(ring)
    V, F = [], []
    rings = []
    K = params['shoulder_rings']
    for k in range(K + 1):
        th = np.pi / 2 * k / K
        inset = r * (1 - np.sin(th))
        xy = ring[:, :2] - out * inset[:, None]
        z = zfun(np.c_[xy, np.zeros(n)]) - r * (1 - np.cos(th))
        rings.append(np.c_[xy, z])
    zf = zt - r
    for k in range(1, params['flank_rings'] + 1):
        s = k / params['flank_rings']
        z = zf * (1 - s)
        xy = ring[:, :2] + back * (np.minimum(zf * params['batter'], params['batter_max']) * s)[:, None]
        rings.append(np.c_[xy, z])
    ids = []
    for R in rings:
        ids.append(list(range(len(V), len(V) + n)))
        V.extend(R)
    for a, b in zip(ids[:-1], ids[1:]):
        for j in range(n):
            q = (j + 1) % n
            F.append([a[j], b[j], b[q]])
            F.append([a[j], b[q], a[q]])
    top = ids[0]
    tris = ops.ear_clip_2d([tuple(V[i][:2]) for i in top])
    if tris is None:
        return None
    for t in tris:
        F.append([top[t[0]], top[t[1]], top[t[2]]])
    bot = ids[-1]
    trb = ops.ear_clip_2d([tuple(V[i][:2]) for i in bot])
    if trb is None:
        return None
    for t in trb:
        F.append([bot[t[0]], bot[t[2]], bot[t[1]]])
    top_faces = list(range(len(F) - len(trb) - len(tris), len(F) - len(trb)))
    return V, F, top_faces


def descriptor_height(Bw, q):
    """Piecewise-linear descriptor top height (Blender z) at plan points q, from the ear-clipped
    descriptor polygon Bw (Blender units); points outside use the nearest triangle's plane."""
    tris = ops.ear_clip_2d([tuple(p) for p in Bw[:, :2]])
    assert tris is not None
    T = Bw[np.array(tris)]
    out = np.zeros(len(q))
    best = np.full(len(q), np.inf)
    for t in T:
        a, b, c = t
        M = np.array([[b[0] - a[0], c[0] - a[0]], [b[1] - a[1], c[1] - a[1]]])
        uv = np.linalg.solve(M, (q[:, :2] - a[:2]).T).T
        w = np.c_[1 - uv.sum(1), uv]
        outside = np.maximum(-w, 0).sum(1)
        z = w @ t[:, 2]
        better = outside < best - 1e-12
        out[better] = z[better]
        best[better] = outside[better]
    return out


def _delaunay_top(mesh, top_faces, spacing, Bw):
    from scipy.spatial import Delaunay
    from matplotlib.path import Path as MPath
    V = mesh['V']
    # rim = boundary of the top faces (ordered cycle)
    topF = [mesh['F'][i] for i in top_faces]
    cyc = ops.boundary_cycles(topF, V)
    assert len(cyc) == 1, len(cyc)
    rim = [a for a, b in cyc[0]]
    poly = V[rim, :2]
    path = MPath(poly)
    lo, hi = poly.min(0), poly.max(0)
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], spacing), np.arange(lo[1], hi[1], spacing))
    g = np.c_[gx.ravel(), gy.ravel()]
    g = g[path.contains_points(g)]
    if len(g):
        d = np.min(np.linalg.norm(g[:, None] - poly[None], axis=2), 1)
        g = g[d > 0.6 * spacing]
    pts = np.vstack([poly, g])
    tri = Delaunay(pts).simplices
    cent = pts[tri].mean(1)
    tri = tri[path.contains_points(cent)]
    # require every rim edge to be present, otherwise keep the ear-clipped cap
    E = set()
    for t in tri:
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            E.add((min(a, b), max(a, b)))
    n = len(rim)
    if not all((min(i, (i + 1) % n), max(i, (i + 1) % n)) in E for i in range(n)):
        return mesh
    nV = len(V)
    newV = np.c_[g, np.zeros(len(g))]
    ids = np.r_[np.array(rim), nV + np.arange(len(g))]
    Vall = np.vstack([V, newV])
    F = [f for i, f in enumerate(mesh['F']) if i not in set(top_faces)]
    for t in tri:
        a, b, c = ids[t]
        # top faces point up: counter-clockwise in plan
        p0, p1, p2 = Vall[a], Vall[b], Vall[c]
        if (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p1[1] - p0[1]) * (p2[0] - p0[0]) < 0:
            b, c = c, b
        F.append(np.array([a, b, c]))
    # interior heights from the descriptor top (exact piecewise-linear top planes)
    if len(g):
        Vall[nV:, 2] = descriptor_height(Bw, Vall[nV:])
    return {'V': Vall, 'F': F, 'UV': [np.zeros((len(f), 2)) for f in F], 'MAT': np.zeros(len(F), np.int64),
            'ORIG': np.full(len(F), CLOSURE)}


def build_context_mass(points, params, hidden_fn=None):
    """Rounded rock/earth mass from a descriptor obstacle top polygon.

    points: [(x, gy, z_top)] in game units (descriptor order). Out-of-map vertices (x <= edge)
    are continued to x = -out_of_map (inferred, not clipped). Returns a mesh dict in Blender world
    units with only unclassified material, plus a report.
    hidden_fn(points) -> bool: True where a point is hidden from the source camera (behind other
    scenery or outside the image); flanks there may batter outwards in every direction.
    """
    P = np.array([[p[0], p[1], p[2]] for p in points], float)
    edge = params['map_edge_x']
    moved = P[:, 0] <= edge
    P[moved, 0] = -params['out_of_map']
    # Blender world
    Bw = np.stack([P[:, 0], -P[:, 1] / S, P[:, 2] / C], 1)
    area = 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1])
    if area < 0:
        Bw = Bw[::-1]
    fine = _resample_closed(Bw, 1.0)
    fine = ops.smooth_cycle(fine, params['corner_sigma'])
    ring = _resample_closed(fine, params['spacing'])
    n = len(ring)
    tang = np.roll(ring[:, :2], -1, 0) - np.roll(ring[:, :2], 1, 0)
    out = np.stack([tang[:, 1], -tang[:, 0]], 1)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    out = ops.smooth_cycle(out, 2.0)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    zt = descriptor_height(Bw, ring)
    ring[:, 2] = zt
    # local feature size: distance to outline points that are not arc-length neighbours
    seg = np.linalg.norm(np.diff(np.vstack([ring, ring[:1]]), axis=0)[:, :2], axis=1)
    arc = np.concatenate([[0], np.cumsum(seg)[:-1]])
    Ltot = seg.sum()
    D = np.linalg.norm(ring[:, None, :2] - ring[None, :, :2], axis=2)
    da = np.abs(arc[:, None] - arc[None, :])
    da = np.minimum(da, Ltot - da)
    D[da < 3 * params['shoulder']] = np.inf
    lfs = D.min(1)
    r = np.minimum(np.minimum(params['shoulder'], 0.6 * zt), 0.35 * lfs)
    # convex corners: the inset must stay below the local radius of curvature
    d1 = np.roll(ring[:, :2], -1, 0) - ring[:, :2]
    d0 = ring[:, :2] - np.roll(ring[:, :2], 1, 0)
    turn = np.arctan2(d0[:, 0] * d1[:, 1] - d0[:, 1] * d1[:, 0], np.einsum('ij,ij->i', d0, d1))
    step = 0.5 * (np.linalg.norm(d0, axis=1) + np.linalg.norm(d1, axis=1))
    kappa = np.maximum(turn, 0) / np.maximum(step, 1e-9)
    kappa = np.maximum.reduce([np.roll(kappa, k) for k in range(-3, 4)])
    r = np.minimum(r, 0.7 / np.maximum(kappa, 1e-9))
    r = np.minimum.reduce([np.roll(r, k) for k in range(-2, 3)])
    # batter only where the flank is hidden from the source camera: away from it (+y) and, out
    # of the map, towards -x; native-facing and in-map side flanks stay steep under the shoulder
    back = np.stack([np.where(ring[:, 0] < params['map_edge_x'], np.minimum(out[:, 0], 0), 0.0),
                     np.clip(out[:, 1], 0, 1)], 1)
    full = np.zeros(n, bool)
    if hidden_fn is not None:
        zf0 = zt - r
        ok = np.ones(n, bool)
        for sfrac in (0.25, 0.5, 0.75, 1.0):
            q = np.c_[ring[:, :2] + out * (np.minimum(zf0 * params['batter'], params['batter_max']) * sfrac)[:, None], zf0 * (1 - sfrac)]
            ok &= hidden_fn(q)
        # require the neighbourhood to agree so the flank does not kink
        full = np.minimum.reduce([np.roll(ok, k) for k in range(-3, 4)])
        back = np.where(full[:, None], out, back)
        back = ops.smooth_cycle(back, 2.0)
    shrink = 1.0
    for attempt in range(6):
        mesh_parts = _mass_rings(ring, out, zt, r * shrink, back, params, lambda q: descriptor_height(Bw, q))
        if mesh_parts is not None:
            break
        shrink *= 0.5
    assert mesh_parts is not None, 'context mass caps'
    V, F, top_faces = mesh_parts
    V = np.array(V)
    mesh = {'V': V, 'F': [np.array(f) for f in F], 'UV': [np.zeros((len(f), 2)) for f in F],
            'MAT': np.zeros(len(F), np.int64), 'ORIG': np.full(len(F), CLOSURE)}
    # rebuild the top cap as a quality Delaunay triangulation of the rim plus interior grid points,
    # every top height taken from the descriptor's piecewise-linear top (flat tops stay flat)
    mesh = _delaunay_top(mesh, top_faces, params['spacing'] * 1.4, Bw)
    vol = signed_volume(mesh)
    assert vol > 0, ('inverted context mass', vol)
    rep = {'outline_samples': n, 'out_of_map_vertices': int(moved.sum()), 'out_of_map_x': -params['out_of_map'] if moved.any() else None,
           'shoulder_radius_max': float((r * shrink).max()), 'shoulder_shrink': shrink, 'faces': len(F),
           'flank_samples_battered_all_directions': int(full.sum())}
    return mesh, rep


BANK_PARAMS = dict(max_edge=5.0, rings=10, phi0=55, phi1=88, sigma=10.0, spacing=2.5, min_drop=0.6, ground_z=0.0,
                   ground_fixed_z=0.6, small_hole=30, batter_scale=1.0, aniso=4.0, embed=3.0, walk_normal_z=0.85, walk_depth_clamp=5.0, max_toward=4.0, view_inset=0.35, clearance=2.0, shade_w=2.0)
# the bank-54 ramp top is a walk surface sloping to the ground: its walkable faces stay fixed
BANK_OVERRIDES = {'Candidate bank 54': {'walk_depth_clamp': 0.0}}
CONTEXT_PARAMS = dict(map_edge_x=2.5, out_of_map=40.0, corner_sigma=6.0, spacing=3.0, shoulder=9.0, shoulder_rings=4,
                      flank_rings=4, batter=0.3, batter_max=12.0)
CONTEXT_OBSTACLES = {'building-094.001': 94, 'building-095.001': 95, 'building-096.001': 96, 'building-097.001': 97}
# neighbour models used as source-camera occluders and for contact/intersection checks
SKIP_NEIGHBOUR_KEYS = ('group-000|building-097', 'group-052', 'group-094', 'terrain')


def neighbour_triangles(npz):
    z = np.load(npz)
    out = {}
    for k in z.files:
        if '|' not in k or any(k.startswith(s) for s in SKIP_NEIGHBOUR_KEYS):
            continue
        out[k] = z[k].astype(np.float64)
    return out


def depth_map(meshes, tri_sets):
    scr, T, own = [], [], []
    vo = 0
    for m in meshes:
        t, _ = mesh_tris(m)
        scr.append(project(m['V']))
        T.append(t + vo)
        vo += len(m['V'])
    for tri in tri_sets:
        scr.append(project(tri.reshape(-1, 3)))
        T.append(np.arange(len(tri) * 3).reshape(-1, 3) + vo)
        vo += len(tri) * 3
    T = np.concatenate(T)
    _, depth, _ = rasterize(np.concatenate(scr), T, np.zeros(len(T), np.int64))
    return depth


def assigned_pixel_mask(layout_path, atlas_path):
    layout = json.loads(Path(layout_path).read_text())
    atlas = np.array(Image.open(atlas_path).convert('RGBA'))
    mask = np.zeros((H, W), bool)
    for t in layout['tiles']:
        blk = atlas[t['ay']:t['ay'] + t['h'], t['ax']:t['ax'] + t['w']]
        ys, xs = np.nonzero(blk[:, :, 3] > 0)
        mask[t['t'] + ys, t['l'] + xs] = True
    return mask


def repair_visibility(new, assigned, protect=(), max_iter=25, margin=0.75, max_total=None, ground_fallback=True):
    """Push inferred closure vertices (never exact-source ones) away from the source camera, along
    the view ray, wherever an inferred face became the first hit on an assigned (or protected)
    pixel. Footprints are unchanged; only depth order is restored. Returns a report."""
    names = list(new)
    pushed_total = {}
    rep = {'iterations': 0, 'vertices_pushed': 0, 'max_push': 0.0}
    for it in range(max_iter):
        scr, T, own, obj = [], [], [], []
        vo = 0
        for gi, n in enumerate(names):
            t, o = mesh_tris(new[n])
            scr.append(project(new[n]['V'])); T.append(t + vo); own.append(o); obj.append(np.full(len(t), gi))
            vo += len(new[n]['V'])
        T = np.concatenate(T); own = np.concatenate(own); obj = np.concatenate(obj)
        P = np.concatenate(scr)
        tid, depth, _ = rasterize(P, T, np.arange(len(T)))
        # depth of exact-source faces alone
        is_tile = np.array([new[names[obj[k]]]['MAT'][own[k]] == 1 for k in range(len(T))])
        _, tdepth, _ = rasterize(P, T[is_tile], np.nonzero(is_tile)[0])
        # inferred faces rasterised with a slightly dilated coverage test: near-ties at shared
        # rim vertices/edges must also resolve to the exact-source face (ray casters differ)
        is_closure = np.array([new[names[obj[k]]]['ORIG'][own[k]] == CLOSURE for k in range(len(T))])
        inf_ids = np.nonzero(is_closure)[0]
        iid, idepth, _ = rasterize(P, T[inf_ids], inf_ids, eps=0.05)
        bad_c = assigned & np.isfinite(tdepth) & (iid >= 0) & (idepth < tdepth + 0.05)
        hit = np.where(tid >= 0, tid, 0)
        bad_f = (tid >= 0) & assigned & np.isfinite(tdepth) & ~is_tile[hit]
        hit = np.where(bad_c, iid, hit)
        depth = np.where(bad_c, idepth, depth)
        bad = bad_c | bad_f
        ys, xs = np.nonzero(bad)
        rep['iterations'] = it
        if len(ys) == 0:
            break
        need = {}
        for y, x in zip(ys, xs):
            k = hit[y, x]
            n = names[obj[k]]
            f = own[k]
            gap = tdepth[y, x] - depth[y, x] + margin
            key = (n, f)
            need[key] = max(need.get(key, 0.0), gap)
        moved = 0
        for (n, f), gap in need.items():
            m = new[n]
            used_tile = np.zeros(len(m['V']), bool)
            for i in np.nonzero(m['MAT'] == 1)[0]:
                used_tile[m['F'][i]] = True
            gap = min(gap, 6.0)
            for v in m['F'][f]:
                if not used_tile[v]:
                    if max_total is not None:
                        key_v = (n, int(v))
                        done = pushed_total.get(key_v, 0.0)
                        if done >= max_total:
                            continue
                        g = min(gap, max_total - done)
                        pushed_total[key_v] = done + g
                    else:
                        g = gap
                    p = m['V'][v] + VIEW * g
                    if p[2] < 0:
                        if not ground_fallback:
                            continue
                        # stay on the ground: move straight back instead (still deeper)
                        p = m['V'][v] + np.array([0.0, g / C, 0.0])
                    m['V'][v] = p
                    moved += 1
                    rep['max_push'] = max(rep['max_push'], float(gap))
        rep['vertices_pushed'] += moved
        rep.setdefault('violations', []).append(int(len(ys)))
        if moved == 0:
            rep['unresolved'] = int(len(ys))
            break
    return rep


def flat_tiles(name, mesh, layout, atlas, min_area=40.0):
    scr = project(mesh['V'])
    out = []
    for t in layout['tiles']:
        if t['name'] != name:
            continue
        q = scr[mesh['F'][t['face']], :2]
        a = abs(sum(q[k, 0] * q[(k + 1) % len(q), 1] - q[(k + 1) % len(q), 0] * q[k, 1] for k in range(len(q)))) / 2
        if a > min_area:
            out.append(t['face'])
    return out


def shading_relief(src_rgb, assigned, k=20.0, amp=4.0):
    """Relief hint from the original art on ASSIGNED stone pixels only: locally darker stone
    (crevices, undercut shadow) is pushed deeper, locally brighter (lit protrusions) nearer, by
    at most amp world units; band-pass (sigma 2.5 px minus 12 px) so the large-scale shape comes
    from the membrane and no detail is created where the art shows no stone."""
    from scipy.ndimage import gaussian_filter
    L = (src_rgb[..., :3].astype(float) / 255) @ np.array([0.299, 0.587, 0.114])
    m = assigned.astype(float)
    ws, wb = gaussian_filter(m, 2.5), gaussian_filter(m, 12)
    ls = gaussian_filter(L * m, 2.5) / np.maximum(ws, 1e-6)
    lb = gaussian_filter(L * m, 12) / np.maximum(wb, 1e-6)
    hint = np.clip((lb - ls) * k, -amp, amp)  # darker than surroundings -> positive = deeper
    conf = np.clip(ws / 0.6, 0, 1) * (wb > 0.05)
    return hint * (conf > 0), conf


def make_hidden(depth, margin=1.0):
    def hidden(q):
        pr = project(q)
        px = np.floor(pr[:, 0]).astype(int)
        py = np.floor(pr[:, 1]).astype(int)
        outside = (px < 0) | (px >= W) | (py < 0) | (py >= H)
        pxc, pyc = np.clip(px, 0, W - 1), np.clip(py, 0, H - 1)
        return outside | (pr[:, 2] > depth[pyc, pxc] + margin)
    return hidden


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    base_npz = rev / 'extract/baseline-geometry.npz'
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    base = {n: ops.from_worker(load(base_npz, n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    layout = json.loads((A / 'atlas-layout.json').read_text())
    atlas = np.array(Image.open(A / 'exact-native-stone-atlas.png').convert('RGBA'))
    neigh = neighbour_triangles(rev / 'context/neighbours-v2.npz')
    new, reports = {}, {}
    assigned = assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    src_rgb = np.array(Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB'))
    shade = shading_relief(src_rgb, assigned)
    for n in ['Candidate bank 52', 'Candidate bank 54']:
        hits = isolated_visibility(base[n])
        D = hidden_skirt_component(base[n], hits)
        prm = dict(BANK_PARAMS, **BANK_OVERRIDES.get(n, {}))
        new[n], reports[n] = revise_bank(n, base[n], hits > 0, D, prm, flat_tiles(n, base[n], layout, atlas), shade)
        reports[n]['params'] = prm
    new['Candidate bank 53'] = base['Candidate bank 53']
    reports['Candidate bank 53'] = {'unchanged': True}
    # closures: hidden test against every open shell, the unchanged groups and neighbours
    shells = dict(new)
    # bank 52: rounded battered closure (hidden behind its own shell except edge slivers)
    clear = np.concatenate([t.reshape(-1, 3) for k, t in neigh.items()
                            if not k.startswith(('group-033|', 'group-036|', 'group-057|'))])
    new['Candidate bank 52'], reports['Candidate bank 52']['closure'] = build_closure(shells['Candidate bank 52'], BANK_PARAMS,
                                                                                    clear_pts=clear)
    # bank 54 (ramp in front of bank 52): wherever a vertical drop would show, close along the
    # view ray into the bank-52 front behind it, so the ramp body is hidden and in contact
    others = [new['Candidate bank 52'], new['Candidate bank 53']] + [base[c] for c in CONTEXT]
    depth_all = depth_map(others + [shells['Candidate bank 54']], list(neigh.values()))
    depth_other = depth_map(others, [])
    new['Candidate bank 54'], reports['Candidate bank 54']['closure'] = build_closure(
        shells['Candidate bank 54'], BANK_PARAMS, make_hidden(depth_all), depth_other)
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in CONTEXT_OBSTACLES.items()}
    first = {n: build_context_mass(pts[n], CONTEXT_PARAMS)[0] for n in CONTEXT}
    for n in CONTEXT:
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT]
        depth = depth_map(occ, list(neigh.values()))
        new[n], reports[n] = build_context_mass(pts[n], CONTEXT_PARAMS, make_hidden(depth))
        reports[n]['descriptor_obstacle'] = CONTEXT_OBSTACLES[n]
    ordered = {n: new[n] for n in ALL}
    reports['visibility_repair'] = repair_visibility(ordered, assigned)
    new = ordered
    for n in ALL:
        if n != 'Candidate bank 53':
            new[n], _ = ops.compact(new[n])
    stage.mkdir(parents=True)
    for n, m in new.items():
        key = n.replace(' ', '-').replace('.001', '')
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'])
    (stage / 'revision-report.json').write_text(json.dumps({'bank_params': BANK_PARAMS, 'context_params': CONTEXT_PARAMS,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps(reports, indent=1, default=float))


if __name__ == '__main__':
    main(*sys.argv[1:3])

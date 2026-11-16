"""Second bank geometry round (v2) on top of the v1 operators (pure numpy/scipy).

Usage: python3 revise_bank_geometry_v2_oct22.py <revision dir> <stage dir (must not exist)>

Same guarantees as v1: every exact-source face is either bitwise identical or (the same 53 large
flat facets of bank 52) split and moved only along the source view ray; the 923 pending pixels
are never assigned; descriptors are not touched. Changes against v1:

* 052  shading relief is low-frequency (sigma 5 / 25 px) and relaxed exact-source sub-faces are
       smooth-shaded (normals only; their emission colour is the exact atlas texel), which removes
       the v1 stipple (cause: a 2.5 px band-pass hint sampled per vertex on flat-shaded sub-faces);
       walk-top bending tolerance 8 view units (<= 4.6 Blender z); all hidden unclassified faces
       connected to the ground are replaced by the closure (fixes the jagged hidden left end) and
       remaining hidden legacy vertices are smoothed along the view ray; closure batter is kept
       clear of every neighbour model; a final pass pushes inferred vertices away from neighbour
       models (view-ray recession for shell vertices, horizontal for closure vertices) until the
       triangle-pair overlap count per neighbour is at or below the approved worker's.
* 053  creases/slits (folded edges) and stepped legacy flanks smoothed by moving unclassified-only
       vertices along the view ray (exact-source faces untouched).
* 054  hidden ramp body: where it cannot show over assigned stone, a convex earth/rubble slope in
       all directions with low-amplitude seeded noise, kept clear of Tree18; elsewhere the v1
       view-ray closure into bank 52.
* 094-097  layered, noise-displaced rock flanks under the EXACT descriptor top outline and top
       heights (no corner rounding), strata ledges/undercuts, hidden flanks battered; material 2 =
       provisional neutral stone (appearance is a separate pending scope).
"""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bank_geometry_lib_oct21 import S, C, VIEW, W, H, project, load, rasterize
import bank_mesh_ops_oct21 as ops
import revise_bank_geometry_oct21 as v1

ALL, BANKS, CONTEXT, CLOSURE = v1.ALL, v1.BANKS, v1.CONTEXT, v1.CLOSURE
PROVISIONAL = 2
BANK_PARAMS = dict(v1.BANK_PARAMS, walk_depth_clamp=8.0, shade_w=2.0)
OVERLAP_TARGET_SOURCE = 'approved worker'
CONTEXT_PARAMS = dict(map_edge_x=2.5, out_of_map=40.0, spacing=2.0, batter=0.35, batter_max=14.0,
                      strata=[0.0, 0.06, 0.16, 0.27, 0.38, 0.50, 0.62, 0.74, 0.87, 1.0],
                      lip=0.9, recess=1.1, noise_amp=1.6, visible_out_max=1.2)


def shading_relief_v2(src_rgb, assigned, k=24.0, amp=6.0):
    from scipy.ndimage import gaussian_filter
    L = (src_rgb[..., :3].astype(float) / 255) @ np.array([0.299, 0.587, 0.114])
    m = assigned.astype(float)
    ws, wb = gaussian_filter(m, 5), gaussian_filter(m, 25)
    ls = gaussian_filter(L * m, 5) / np.maximum(ws, 1e-6)
    lb = gaussian_filter(L * m, 25) / np.maximum(wb, 1e-6)
    hint = np.clip((lb - ls) * k, -amp, amp)
    conf = np.clip(ws / 0.6, 0, 1) * (wb > 0.05)
    return hint * (conf > 0), conf


def tile_vertices(m):
    t = np.zeros(len(m['V']), bool)
    for i in np.nonzero(m['MAT'] == 1)[0]:
        t[m['F'][i]] = True
    return t


def view_ray_smooth(m, movable, iters=30, lam=0.5):
    """Uniform-Laplacian smoothing restricted to moves along the source view ray."""
    n = len(m['V'])
    rows, cols = [], []
    for f in m['F']:
        for a, b in zip(f, np.roll(f, -1)):
            rows += [a, b]; cols += [b, a]
    from scipy.sparse import coo_matrix
    A = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n)).tocsr()
    A.data[:] = 1.0
    deg = np.asarray(A.sum(1)).ravel()
    idx = np.nonzero(movable & (deg > 0))[0]
    V = m['V']
    for _ in range(iters):
        avg = (A @ V) / np.maximum(deg, 1)[:, None]
        d = ((avg - V) @ VIEW)[idx]
        V[idx] += lam * d[:, None] * VIEW
    return int(len(idx))


def steep_visible(m, limit=0.25):
    """Visible (source-camera first-hit) faces seen nearly edge-on: the dark slits in solid views."""
    hits = v1.isolated_visibility(m)
    n = np.array([ops.newell(m['V'][f]) for f in m['F']])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    return int(((hits > 0) & ((n @ -VIEW) < limit)).sum())


def folded_edges(m, cos_limit=-0.5):
    e2f = ops.edge_faces(m['F'])
    nrm = [ops.newell(m['V'][f]) for f in m['F']]
    nrm = [x / max(np.linalg.norm(x), 1e-12) for x in nrm]
    return sum(1 for e, fs in e2f.items() if len(fs) == 2 and nrm[fs[0]] @ nrm[fs[1]] < cos_limit)


def overlap_counts(m, neigh, keys):
    T, o = v1.mesh_tris(m)
    TA = m['V'][T]
    out = {}
    for k in keys:
        tri = neigh[k]
        lo, hi = tri.reshape(-1, 3).min(0) - 1, tri.reshape(-1, 3).max(0) + 1
        sel = np.nonzero((TA.max(1) >= lo).all(1) & (TA.min(1) <= hi).all(1))[0]
        P = ops.tri_tri_pairs(TA[sel], tri) if len(sel) else []
        out[k] = (len(P), [int(o[sel[i]]) for i, _ in P], [tri[j].mean(0) for _, j in P])
    return out


def reduce_overlaps(m, neigh, targets, step=1.0, max_iter=60):
    """Move inferred vertices of faces intersecting a neighbour model until the pair count per
    neighbour is at or below its target. Shell vertices (incl. relaxed exact-source sub-face
    vertices) recede along the view ray (footprint and UV invariant); closure vertices move
    horizontally away from the touched neighbour triangle. Unrelaxed exact-source vertices never
    move."""
    fixed = np.zeros(len(m['V']), bool)
    for i in np.nonzero((m['MAT'] == 1))[0]:
        fixed[m['F'][i]] = True
    relaxed_tile = np.zeros(len(m['V']), bool)
    orig_count = {}
    for i, o in enumerate(m['ORIG']):
        if m['MAT'][i] == 1:
            orig_count[o] = orig_count.get(o, 0) + 1
    for i, o in enumerate(m['ORIG']):
        if m['MAT'][i] == 1 and orig_count[o] > 1:
            relaxed_tile[m['F'][i]] = True
    exact_fixed = fixed & ~relaxed_tile
    closure_v = np.zeros(len(m['V']), bool)
    shell_v = np.zeros(len(m['V']), bool)
    for i, f in enumerate(m['F']):
        (closure_v if m['ORIG'][i] == CLOSURE else shell_v)[f] = True
    closure_only = closure_v & ~shell_v
    hist = []
    for it in range(max_iter):
        c = overlap_counts(m, neigh, list(targets))
        hist.append({k: v[0] for k, v in c.items()})
        bad = [k for k in targets if c[k][0] > targets[k]]
        if not bad:
            break
        moved = 0
        for k in bad:
            _, faces, cents = c[k]
            push = {}
            for f, ce in zip(faces, cents):
                for v in m['F'][f]:
                    if exact_fixed[v]:
                        continue
                    push.setdefault(int(v), []).append(ce)
            for v, cs in push.items():
                if closure_only[v]:
                    d = m['V'][v][:2] - np.mean(cs, 0)[:2]
                    nd = np.linalg.norm(d)
                    if nd > 1e-6:
                        m['V'][v][:2] += d / nd * step
                        moved += 1
                else:
                    m['V'][v] = m['V'][v] + VIEW * step
                    moved += 1
        if moved == 0:
            break
    return {'iterations': len(hist), 'history': hist[:3] + hist[-2:], 'final': hist[-1], 'targets': targets}


def closure_v2(m, params, assigned_depth, clear_tree, all_dir, seed, view_fallback_depth=None):
    """v1 closure with (a) all-direction convex rubble slope where it cannot cover assigned stone,
    (b) neighbour clearance, (c) low-amplitude seeded noise on the slope; view-ray closure where
    a slope would show over assigned stone."""
    rng = np.random.default_rng(seed)

    def hidden_from_assigned(q):
        pr = project(q)
        px = np.floor(pr[:, 0]).astype(int)
        py = np.floor(pr[:, 1]).astype(int)
        inside = (px >= 0) & (px < W) & (py >= 0) & (py < H)
        pxc, pyc = np.clip(px, 0, W - 1), np.clip(py, 0, H - 1)
        d = assigned_depth[pyc, pxc]
        return ~inside | ~np.isfinite(d) | (pr[:, 2] > d + 0.75)

    return v1.build_closure(m, dict(params, all_dir=all_dir, noise_seed=int(rng.integers(1 << 30))),
                            hidden_from_assigned, view_fallback_depth, clear_pts=None, clear_tree=clear_tree)


def build_layered_mass(points, params, hidden_fn, seed, alpha=None):
    """Layered rock mass under the exact descriptor top outline/heights (out-of-map vertices
    continued to x=-out_of_map)."""
    rng = np.random.default_rng(seed)
    P = np.array([[p[0], p[1], p[2]] for p in points], float)
    moved = P[:, 0] <= params['map_edge_x']
    P[moved, 0] = -params['out_of_map']
    Bw = np.stack([P[:, 0], -P[:, 1] / S, P[:, 2] / C], 1)
    area = 0.5 * np.sum(Bw[:, 0] * np.roll(Bw[:, 1], -1) - np.roll(Bw[:, 0], -1) * Bw[:, 1])
    if area < 0:
        Bw = Bw[::-1]
    ring = v1._resample_closed(Bw, params['spacing'])
    # keep every descriptor corner exactly
    ring = np.vstack([ring, Bw])
    seg_t = []
    L = np.sum(np.linalg.norm(np.diff(np.vstack([Bw, Bw[:1]]), axis=0)[:, :2], axis=1))
    cum = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(np.vstack([Bw, Bw[:1]]), axis=0)[:, :2], axis=1))])
    ring = []
    for i in range(len(Bw)):
        a, b = Bw[i], Bw[(i + 1) % len(Bw)]
        n = max(1, int(np.linalg.norm((b - a)[:2]) / params['spacing']))
        for k in range(n):
            ring.append(a + (b - a) * k / n)
            seg_t.append((cum[i] + np.linalg.norm((b - a)[:2]) * k / n) / L)
    ring = np.array(ring)
    seg_t = np.array(seg_t)
    n = len(ring)
    ring[:, 2] = v1.descriptor_height(Bw, ring)
    tang = np.roll(ring[:, :2], -1, 0) - np.roll(ring[:, :2], 1, 0)
    out = np.stack([tang[:, 1], -tang[:, 0]], 1)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    out = ops.smooth_cycle(out, 1.5)
    out /= np.maximum(np.linalg.norm(out, axis=1), 1e-9)[:, None]
    zt = ring[:, 2]
    strata = params['strata']

    def noise(phase_seed, freq_set=(3, 7, 13)):
        r = np.random.default_rng(phase_seed)
        v = np.zeros(n)
        for f in freq_set:
            v += np.sin(2 * np.pi * (f * seg_t + r.random())) / f ** 0.6
        return v / np.abs(v).max()

    # batter only where the battered flank is hidden from the source camera
    full = np.zeros(n, bool)
    if hidden_fn is not None:
        ok = np.ones(n, bool)
        for sfrac in (0.25, 0.5, 0.75, 1.0):
            q = np.c_[ring[:, :2] + out * (np.minimum(zt * params['batter'], params['batter_max']) * sfrac)[:, None], zt * (1 - sfrac)]
            ok &= hidden_fn(q)
        full = np.minimum.reduce([np.roll(ok, k) for k in range(-3, 4)])
    fw = ops.smooth_cycle(full[:, None].astype(float), 2.0)[:, 0]
    rings = []
    for k, s in enumerate(strata):
        z = zt * (1 - s)
        if k == 0:
            off = np.zeros(n)
        else:
            # gentle strata: ledge/undercut alternation smoothed by noise that drifts along the
            # outline, so bands wander instead of stacking as uniform plates
            base = params['lip'] * np.cos(np.pi * k) * 0.5 + (params['lip'] - params['recess']) * 0.5
            off = base + params['noise_amp'] * noise(int(rng.integers(1 << 30)))
            # visible (non-battered) flanks may only push out a little beyond the top outline
            off = np.where(fw > 0.5, off + np.minimum(zt * params['batter'], params['batter_max']) * s,
                           np.minimum(off, params['visible_out_max']))
            off = np.where(zt < 1.0, 0.0, off)
            if alpha is not None:
                off = off * alpha
        xy = ring[:, :2] + out * off[:, None]
        rings.append(np.c_[xy, z])
    V, F = [], []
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
    assert tris is not None, 'top cap'
    n_before = len(F)
    for t in tris:
        F.append([top[t[0]], top[t[1]], top[t[2]]])
    top_faces = list(range(n_before, len(F)))
    bot = ids[-1]
    trb = ops.ear_clip_2d([tuple(V[i][:2]) for i in bot])
    if trb is None:
        c = np.mean([V[i] for i in bot], 0)
        c[2] = 0.0
        ci = len(V)
        V.append(c)
        for j in range(n):
            F.append([bot[(j + 1) % n], bot[j], ci])
    else:
        for t in trb:
            F.append([bot[t[0]], bot[t[2]], bot[t[1]]])
    mesh = {'V': np.array(V), 'F': [np.array(f) for f in F], 'UV': [np.zeros((len(f), 2)) for f in F],
            'MAT': np.full(len(F), PROVISIONAL), 'ORIG': np.full(len(F), CLOSURE)}
    nf0 = len(mesh['F'])
    if np.ptp(Bw[:, 2]) < 1e-6:
        top_mode = 'flat: exact ear clip'
    else:
        mesh = v1._delaunay_top(mesh, top_faces, params['spacing'] * 1.6, Bw)
        top_mode = 'delaunay'
    if len(mesh['F']) == nf0 and top_mode != 'flat: exact ear clip':
        # Delaunay could not keep every rim edge (concave outline): refine the ear-clipped cap
        # instead; every top height still comes from the descriptor
        region = np.zeros(nf0, bool)
        region[top_faces] = True
        nv0 = len(mesh['V'])
        mesh, region = ops.refine(mesh, region, params['spacing'] * 2.0, rounds=12)
        mesh['V'][nv0:, 2] = v1.descriptor_height(Bw, mesh['V'][nv0:])
        top_mode = 'refined ear clip'
    mesh['MAT'] = np.full(len(mesh['F']), PROVISIONAL)
    mesh['ORIG'] = np.full(len(mesh['F']), CLOSURE)
    mesh['UV'] = [np.zeros((len(f), 2)) for f in mesh['F']]
    vol = v1.signed_volume(mesh)
    assert vol > 0, vol
    top_err = float(np.abs(mesh['V'][top][:, 2] - v1.descriptor_height(Bw, mesh['V'][top])).max())
    return mesh, {'outline_samples': n, 'top_cap': top_mode, 'descriptor_corners_kept_exactly': True, 'top_height_max_error': top_err,
                  'out_of_map_vertices': int(moved.sum()), 'battered_samples': int(full.sum()), 'strata': strata,
                  'faces': len(mesh['F'])}


def dense_cloud(tris, spacing=1.5, cap=80):
    pts = [tris.reshape(-1, 3), tris.mean(1)]
    e = np.maximum(np.linalg.norm(tris[:, 1] - tris[:, 0], axis=1), np.linalg.norm(tris[:, 2] - tris[:, 0], axis=1))
    for t, L in zip(tris[e > 2 * spacing], e[e > 2 * spacing]):
        n = int(min(cap, np.ceil(L / spacing)))
        i, j = np.mgrid[0:n + 1, 0:n + 1]
        ok = i + j <= n
        a, b = i[ok] / n, j[ok] / n
        pts.append(t[0] + a[:, None] * (t[1] - t[0]) + b[:, None] * (t[2] - t[0]))
    return np.concatenate(pts)


def frozen_near(mesh, tree, dist):
    d, _ = tree.query(mesh['V'])
    near = d < dist
    return np.array([near[f].any() for f in mesh['F']], bool)


def fix_53(m):
    """Slits: visible faces seen nearly edge-on get their unclassified-only vertices moved along
    the view ray towards the local depth average (kept only where the slit count drops); stepped
    hidden flanks: gentle view-ray smoothing of hidden unclassified-only vertices (kept only if
    no new folds appear). Exact-source faces never move."""
    tv = tile_vertices(m)
    hits = v1.isolated_visibility(m)
    movable = ~tv & (m['V'][:, 2] > 0.6)
    rep = {}
    n = np.array([ops.newell(m['V'][f]) for f in m['F']])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    steep = np.nonzero((hits > 0) & ((n @ -VIEW) < 0.25))[0]
    sel = np.zeros(len(m['V']), bool)
    for i in steep:
        sel[m['F'][i]] = True
    sel &= movable
    V0 = m['V'].copy()
    s0 = steep_visible(m)
    view_ray_smooth(m, sel, iters=60, lam=0.6)
    s1 = steep_visible(m)
    if s1 >= s0:
        m['V'] = V0
    rep['slit_vertices_moved'] = int(sel.sum()) if s1 < s0 else 0
    hid = movable.copy()
    for i, f in enumerate(m['F']):
        if hits[i] > 0:
            hid[f] = False
    V1 = m['V'].copy()
    f0 = folded_edges(m)
    view_ray_smooth(m, hid, iters=12, lam=0.3)
    if folded_edges(m) > f0 or steep_visible(m) > steep_visible({**m, 'V': V1}):
        m['V'] = V1
        rep['hidden_smoothing'] = 'rejected (would add folds)'
    else:
        rep['hidden_smoothing'] = int(hid.sum())
    return rep


def retract_closure(m, neigh, targets, step=1.0, max_iter=40):
    """Closure-only vertices of faces that intersect a neighbour model move horizontally towards
    the bank interior (plan centroid) until the per-neighbour pair count is at or below target."""
    shell_v = np.zeros(len(m['V']), bool)
    for i, f in enumerate(m['F']):
        if m['ORIG'][i] != CLOSURE:
            shell_v[f] = True
    centre = m['V'][shell_v][:, :2].mean(0)
    hist = []
    for it in range(max_iter):
        c = overlap_counts(m, neigh, list(targets))
        hist.append({k: v[0] for k, v in c.items()})
        bad = [k for k in targets if c[k][0] > targets[k]]
        if not bad:
            break
        verts = set()
        for k in bad:
            for f in c[k][1]:
                if m['ORIG'][f] == CLOSURE:
                    verts.update(int(v) for v in m['F'][f] if not shell_v[v])
        if not verts:
            break
        vs = np.array(sorted(verts))
        d = centre - m['V'][vs, :2]
        m['V'][vs, :2] += d / np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None] * step
    return {'iterations': len(hist), 'start': hist[0], 'final': hist[-1], 'targets': targets}


def v1_relaxed_set(rev, name):
    """Approved-worker ids of the exact-source faces v1 split/moved (the only ones v2 may move)."""
    import check_bank_geometry_oct21 as ck
    c = ck.load_stage(rev / 'stage-v1', name)
    b = ops.from_worker(load(rev / 'extract/baseline-geometry.npz', name))
    subs = {}
    for i, o in enumerate(c['ORIG']):
        if o >= 0 and c['MAT'][i] == 1:
            subs.setdefault(int(o), []).append(i)
    out = []
    for f in np.nonzero(b['MAT'] == 1)[0]:
        ids = subs.get(int(f), [])
        if not (len(ids) == 1 and np.array_equal(c['V'][c['F'][ids[0]]], b['V'][b['F'][f]])):
            out.append(int(f))
    return out


def is_up(m, f, lim):
    nz = ops.newell(m['V'][m['F'][f]])
    return nz[2] > lim * np.linalg.norm(nz)


def retract_inward(m, closure_only, neigh, targets, step=1.0, max_iter=25):
    """Closure-only vertices of faces still meeting a neighbour move horizontally into the bank
    (towards the plan centroid of the shell), i.e. further inside the source-camera shadow."""
    centre = m['V'][~closure_only][:, :2].mean(0)
    hist = []
    for it in range(max_iter):
        c = overlap_counts(m, neigh, list(targets))
        hist.append({k: v[0] for k, v in c.items() if v[0]})
        bad = [k for k in targets if c[k][0] > targets[k]]
        if not bad:
            break
        hit = np.zeros(len(m['V']), bool)
        for k in bad:
            for f in c[k][1]:
                if m['ORIG'][f] == CLOSURE:
                    hit[m['F'][f]] = True
        hit &= closure_only
        if not hit.any():
            break
        vs = np.nonzero(hit)[0]
        d = centre - m['V'][vs, :2]
        m['V'][vs, :2] += d / np.maximum(np.linalg.norm(d, axis=1), 1e-9)[:, None] * step
    return {'iterations': len(hist), 'start': hist[0], 'final': hist[-1]}


def retract_alpha(mb, m0, closure_only, neigh, targets, max_iter=8):
    """Closure-only vertices are blended between the battered closure (mb) and the unbattered one
    (m0, same topology); alpha is halved around faces that intersect a neighbour model."""
    alpha = np.ones(len(mb['V']))
    m = {**mb, 'V': mb['V'].copy()}
    hist = []
    for it in range(max_iter):
        m['V'][closure_only] = m0['V'][closure_only] + alpha[closure_only, None] * (mb['V'][closure_only] - m0['V'][closure_only])
        c = overlap_counts(m, neigh, list(targets))
        hist.append({k: v[0] for k, v in c.items() if v[0]})
        bad = [k for k in targets if c[k][0] > targets[k]]
        if not bad:
            break
        hit = np.zeros(len(m['V']), bool)
        for k in bad:
            for f in c[k][1]:
                if m['ORIG'][f] == CLOSURE:
                    hit[m['F'][f]] = True
        hit &= closure_only
        if not hit.any():
            break
        # spread to the 2-ring so the retraction stays smooth
        for _ in range(2):
            grow = hit.copy()
            for f in m['F']:
                if hit[f].any():
                    grow[f] = True
            hit = grow & closure_only
        alpha[hit] *= 0.4 if it < max_iter - 1 else 0.0
    return m, {'iterations': len(hist), 'start': hist[0], 'final': hist[-1], 'targets': {k: v for k, v in targets.items() if v}}


def main(rev, stage):
    rev, stage = Path(rev), Path(stage)
    assert not stage.exists(), stage
    rhp = json.loads(Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/active/croisement03/baseline/Croisement03.rhp.json').read_text())
    base = {n: ops.from_worker(load(rev / 'extract/baseline-geometry.npz', n)) for n in ALL}
    A = rev.parent / 'bank-completion-oct21-v1/approved-source-v1'
    assigned = v1.assigned_pixel_mask(A / 'atlas-layout.json', A / 'exact-native-stone-atlas.png')
    src_rgb = np.array(Image.open(rev.parent.parent / 'baseline/covered.png').convert('RGB'))
    shade = v1.shading_relief(src_rgb, assigned)
    neigh = v1.neighbour_triangles(rev / 'context/neighbours-v2.npz')
    allpts = np.concatenate([dense_cloud(t) for t in neigh.values()])
    tree = cKDTree(allpts)
    new, reports = {}, {}
    shells = {}
    for n in ['Candidate bank 52', 'Candidate bank 54']:
        hits = v1.isolated_visibility(base[n])
        if n == 'Candidate bank 52':
            D = hidden_ground_component(base[n], hits)
        else:
            D = v1.hidden_skirt_component(base[n], hits)
        prm = dict(BANK_PARAMS, **v1.BANK_OVERRIDES.get(n, {}))
        frozen = frozen_near(base[n], tree, 3.0)
        # at most the exact-source faces v1 moved, minus walkable tops (they stay bitwise identical)
        allowed = [f for f in v1_relaxed_set(rev, n) if not frozen[f] and not is_up(base[n], f, BANK_PARAMS['walk_normal_z'])]
        shells[n], reports[n] = v1.revise_bank(n, base[n], hits > 0, D, prm, allowed, shade, frozen=frozen)
        reports[n].update({'params': prm, 'removed_hidden_faces': int(D.sum()), 'faces_frozen_near_neighbours': int(frozen.sum()),
                           'exact_source_faces_allowed_to_move': len(allowed)})
    # ---- 052 closure: battered and unbattered versions, retracted where it meets a neighbour
    sh = shells['Candidate bank 52']
    mb, reports['Candidate bank 52']['closure'] = v1.build_closure(sh, dict(BANK_PARAMS))
    m0, _ = v1.build_closure(sh, dict(BANK_PARAMS, batter_scale=0.0))
    assert len(mb['V']) == len(m0['V']) and len(mb['F']) == len(m0['F'])
    closure_only = np.zeros(len(mb['V']), bool)
    closure_only[len(sh['V']):] = True
    appr = overlap_counts(base['Candidate bank 52'], neigh, list(neigh))
    targets = {k: v[0] for k, v in appr.items()}
    m52, reports['Candidate bank 52']['closure_retraction'] = retract_alpha(mb, m0, closure_only, neigh, targets)
    reports['Candidate bank 52']['closure_inward_retraction'] = retract_inward(m52, closure_only, neigh, targets)
    # hidden legacy vertices (left end): smooth along the view ray
    tv = tile_vertices(m52)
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
    reports['Candidate bank 52']['hidden_legacy_vertices_smoothed'] = view_ray_smooth(m52, hid)
    new['Candidate bank 52'] = m52
    # ---- 053
    b53 = base['Candidate bank 53']
    m53 = {k: (v.copy() if isinstance(v, np.ndarray) else list(v)) for k, v in b53.items()}
    rep53 = {'folded_edges_before': folded_edges(m53), 'steep_visible_faces_before': steep_visible(m53)}
    rep53.update(fix_53(m53))
    rep53.update({'folded_edges_after': folded_edges(m53), 'steep_visible_faces_after': steep_visible(m53)})
    reports['Candidate bank 53'] = rep53
    new['Candidate bank 53'] = m53
    # ---- 054: v1 closure (view ray into bank 52 where a drop would show)
    others = [new['Candidate bank 52'], new['Candidate bank 53']] + [base[c] for c in CONTEXT]
    depth_all = v1.depth_map(others + [shells['Candidate bank 54']], list(neigh.values()))
    depth_other = v1.depth_map(others, [])
    new['Candidate bank 54'], reports['Candidate bank 54']['closure'] = v1.build_closure(
        shells['Candidate bank 54'], BANK_PARAMS, v1.make_hidden(depth_all), depth_other)
    # ---- 094-097 layered rock masses, offsets retracted where they meet neighbour models
    pts = {n: [(p['x'], p['y'], p['z_top']) for p in rhp['sight_obstacles'][k]['points']] for n, k in v1.CONTEXT_OBSTACLES.items()}
    first = {n: build_layered_mass(pts[n], CONTEXT_PARAMS, None, 90 + i)[0] for i, n in enumerate(CONTEXT)}
    for i, n in enumerate(CONTEXT):
        occ = [new[b] for b in BANKS] + [first[c] for c in CONTEXT]
        hide = v1.make_hidden(v1.depth_map(occ, list(neigh.values())))
        appr_c = overlap_counts(base[n], neigh, list(neigh))
        tgt = {k: v[0] for k, v in appr_c.items()}
        alpha = None
        for it in range(6):
            mesh, rep = build_layered_mass(pts[n], CONTEXT_PARAMS, hide, 90 + i, alpha)
            c = overlap_counts(mesh, neigh, list(neigh))
            bad = {k: c[k][0] for k in c if c[k][0] > max(tgt[k], 0)}
            if not bad:
                break
            nring = rep['outline_samples']
            if alpha is None:
                alpha = np.ones(nring)
            for k in bad:
                for f in c[k][1]:
                    if f < (len(CONTEXT_PARAMS['strata']) - 1) * nring * 2:
                        j = (f // 2) % nring
                        alpha[max(0, j - 3):j + 4] *= 0.5
        rep['neighbour_overlap_pairs'] = {k: [tgt[k], c[k][0]] for k in c if tgt[k] or c[k][0]}
        new[n], reports[n] = mesh, rep
        reports[n]['descriptor_obstacle'] = v1.CONTEXT_OBSTACLES[n]
        reports[n]['material'] = 'provisional neutral stone (appearance pending, separate scope)'
    # ---- exact-source protection, then re-check 052 closure overlaps
    ordered = {n: new[n] for n in ALL}
    reports['visibility_repair'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    co = np.zeros(len(ordered['Candidate bank 52']['V']), bool)
    co[len(sh['V']):] = True
    reports['Candidate bank 52']['closure_inward_retraction_after_repair'] = retract_inward(ordered['Candidate bank 52'], co, neigh, targets)
    reports['visibility_repair_2'] = v1.repair_visibility(ordered, assigned, max_total=10.0, ground_fallback=False)
    new = ordered
    keys = list(neigh)
    for n in BANKS:
        a = overlap_counts(base[n], neigh, keys)
        c = overlap_counts(new[n], neigh, keys)
        reports[n]['neighbour_overlap_pairs'] = {k: [a[k][0], c[k][0]] for k in keys if a[k][0] or c[k][0]}
    for n in ALL:
        if n != 'Candidate bank 53':
            new[n], _ = ops.compact(new[n])
    stage.mkdir(parents=True)
    for n, m in new.items():
        key = n.replace(' ', '-').replace('.001', '')
        smooth = np.array([m['MAT'][i] != 1 for i in range(len(m['F']))], bool)
        if n != 'Candidate bank 53':
            cnt = {}
            for i, o in enumerate(m['ORIG']):
                if m['MAT'][i] == 1:
                    cnt[o] = cnt.get(o, 0) + 1
            for i, o in enumerate(m['ORIG']):
                if m['MAT'][i] == 1 and cnt[o] > 1:
                    smooth[i] = True
        else:
            smooth[:] = False
        np.savez_compressed(stage / f'{key}.npz', V=m['V'], F=np.array(m['F'], dtype=object), UV=np.array(m['UV'], dtype=object),
                            MAT=m['MAT'], ORIG=m['ORIG'], SMOOTH=smooth)
    (stage / 'revision-report.json').write_text(json.dumps({'round': 'v2', 'bank_params': BANK_PARAMS, 'context_params': CONTEXT_PARAMS,
                                                            'groups': reports}, indent=1, default=float) + '\n')
    print(json.dumps({n: {k: v for k, v in r.items() if k in ('neighbour_overlap_pairs', 'closure_retraction', 'folded_edges_before', 'folded_edges_after', 'steep_visible_faces_before', 'steep_visible_faces_after', 'removed_hidden_faces', 'exact_source_faces_allowed_to_move', 'top_cap', 'iterations', 'violations', 'unresolved')}
                      for n, r in reports.items() if isinstance(r, dict)}, indent=1, default=float))


def assigned_exact_depth(meshes, assigned):
    scr, T = [], []
    vo = 0
    for m in meshes:
        t, o = v1.mesh_tris(m)
        sel = m['MAT'][o] == 1
        scr.append(project(m['V']))
        T.append(t[sel] + vo)
        vo += len(m['V'])
    T = np.concatenate(T)
    _, depth, _ = rasterize(np.concatenate(scr), T, np.zeros(len(T), np.int64))
    return np.where(assigned, depth, np.inf)


def hidden_ground_component(mesh, hits):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    nf = len(mesh['F'])
    V = mesh['V']
    Hm = (mesh['MAT'] == 0) & (hits == 0)
    rows, cols = [], []
    for e, fs in ops.edge_faces(mesh['F']).items():
        hs = [f for f in fs if Hm[f]]
        for i in range(len(hs) - 1):
            rows.append(hs[i]); cols.append(hs[i + 1])
    _, lab = connected_components(coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(nf, nf)), directed=False)
    base = np.array([Hm[f] and V[mesh['F'][f], 2].min() < 0.5 for f in range(nf)])
    D0 = np.isin(lab, np.unique(lab[base])) & Hm
    # reuse the v1 stranding protection by temporarily presenting D0 as the skirt set
    return v1.protect_strands(mesh, D0)


if __name__ == '__main__':
    main(*sys.argv[1:3])

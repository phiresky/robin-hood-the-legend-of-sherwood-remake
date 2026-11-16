"""v2 of bake.py (candidates-v1 review: per-facet view switching made a mosaic in the game-camera view, and
unseen surfaces got flat nearest-texel smears). Changes: view0 is preferred while its facing cosine is
within VIEW0_BAND of the best view; texels no view supplies take a 3D mirror continuation (nearest
pool point q of the group's supplied + exact texels, colour of the pool point nearest 2q - p), so
texture continues instead of smearing; off-face atlas domain texels (never rendered, Closest
sampling) keep the in-tile nearest rule. Output candidates-v2. Everything else as bake.py:

Bake the restored bank stone sheet onto the user-approved 052/053/054 receivers (private candidate).

run_blender.sh bake.py   (holds ONE shared FIFO render slot; prlimit 8 GiB)

The bank packet is not a reviewed-workspace packet (no reviewed ownership buffers), so the library
stage (bake_reviewed_asset.stage) cannot bind it; this applies the same per-texel rules directly:
  * receivers: faces of 'Unclassified inferred bank surface' on UV layer 'Inferred surface unwrap'
    -> one NEW image per group; and the fill-domain texels of the exact-source atlas (alpha 0, inside
    an atlas tile, source pixel not one of the 923 pending pixels == semantic-atlas-v3.png white)
    -> ONE new filled copy of the atlas shared by the three groups;
  * per texel: candidate views ordered by facing cosine (normal . view direction > 0); the first view
    whose projected pixel is editable in the approved mask (alpha 0), whose first hit (all three
    approved groups, the objects rendered in the packet) is this surface point, and whose bilinear
    footprint has supported editable pixels (not navy-like background, not near-black where the solid
    reference is lit) supplies the colour (bilinear over supported editable pixels only);
  * residual texels inside the receiver coverage that no view supplies take the nearest supplied
    texel of the same image (atlas: nearest supplied or exact texel inside the same tile rectangle);
    never neutral gray.
Protected and verified: every atlas texel with alpha > 0 and the 442 pending texels stay byte-identical
(RGBA) and only domain texels are written. Geometry/UVs identical to the approved masters. Writes
<work>/candidates-v1/group-05X.blend (editable master) + group-05X.glb, filled atlas, inferred
images, provenance PNGs and bake-report.json.
"""
import sys, json, hashlib, shutil, time
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image
from scipy.spatial import cKDTree
from scipy.ndimage import distance_transform_edt, binary_dilation, find_objects

WT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WT / 'level-editor/refinement'))
from render_slots import acquire, release
POOL = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
CAND = L / 'bank-geometry-revision-oct21-v1/candidates-v6'
FI = L / 'bank-appearance-fill-input-oct23-v1'
WORK = L / 'bank-appearance-oct23-v1'
E = WORK / 'experiment'
OUT = WORK / 'candidates-v2'
PEND = L / 'bank-residual-exposed-stone-trial-oct20-v1/candidate-domain.png'
GROUPS = {'group-052': ('Candidate bank 52', '8babceaca62e10f088ec3803c39810299f1eb926b6fe85bb16d497818afd0fbc', '0371c5ef00797724d001a4403dd8332ec505e7c58f26fa69200a8d9359aedac5', 1024),
          'group-053': ('Candidate bank 53', '3dee7ae8ecf256eec88ce62cc53917e12e6854690ba59ff1d757989a807a46db', '7312c71f1ab319b923e6eb48857e639bbb53a6e4c6d80a9d2edfabaa7f6079fc', 512),
          'group-054': ('Candidate bank 54', 'e4c64bef123b5b8c709f1f613d957452e3f637a2c2f17f3df6b223645ca49583', '6692c9f2568069342476595c865f89dabc5b201a8cbcb7ea50247253156dd77d', 512)}
UNKNOWN, EXACT, INF_UV = 'Unclassified inferred bank surface', 'Private exact-source stone atlas', 'Inferred surface unwrap'
NAVY = np.array([16, 32, 51])
HIT_TOL = 0.05
VIEW0_BAND = 0.3  # view0 (original game camera) is preferred while its cosine is within this band of the best view
PAD = 4


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(WT).free >= 10 * 1024 ** 3, 'disk reserve'


def geometry(o):
    me = o.data
    co = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co)
    lv = np.zeros(len(me.loops), np.int32); me.loops.foreach_get('vertex_index', lv)
    ls = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('loop_start', ls)
    mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
    sm = np.zeros(len(me.polygons), bool); me.polygons.foreach_get('use_smooth', sm)
    uv = {}
    for u in me.uv_layers:
        a = np.zeros(len(me.loops) * 2, np.float32); u.data.foreach_get('uv', a); uv[u.name] = hashlib.sha256(a.tobytes()).hexdigest()
    h = hashlib.sha256()
    for a in (co, lv, ls, mi, sm, np.array([x for r in o.matrix_world for x in r], np.float64)):
        h.update(a.tobytes())
    return dict(geometry_sha256=h.hexdigest(), uv_sha256=uv, vertices=len(me.vertices), faces=len(me.polygons),
                uv_active=me.uv_layers.active.name, uv_render=next(u.name for u in me.uv_layers if u.active_render))


def raster(tri_uv, W, H):
    """Texel centres (png row-major, row 0 = top) inside each UV triangle -> (tri index, texel xy, barycentrics)."""
    P = np.stack([tri_uv[..., 0] * W, (1 - tri_uv[..., 1]) * H], -1)  # pixel space
    out_t, out_x, out_y, out_b = [], [], [], []
    for t, (a, b, c) in enumerate(P):
        x0, x1 = int(np.floor(min(a[0], b[0], c[0]) - .5)), int(np.ceil(max(a[0], b[0], c[0]) - .5))
        y0, y1 = int(np.floor(min(a[1], b[1], c[1]) - .5)), int(np.ceil(max(a[1], b[1], c[1]) - .5))
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W - 1), min(y1, H - 1)
        if x1 < x0 or y1 < y0:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1), np.arange(y0, y1 + 1))
        px, py = xs.ravel() + .5, ys.ravel() + .5
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        l1 = ((b[1] - c[1]) * (px - c[0]) + (c[0] - b[0]) * (py - c[1])) / d
        l2 = ((c[1] - a[1]) * (px - c[0]) + (a[0] - c[0]) * (py - c[1])) / d
        l3 = 1 - l1 - l2
        e = -1e-9
        inside = (l1 >= e) & (l2 >= e) & (l3 >= e)
        if not inside.any():
            continue
        out_t.append(np.full(inside.sum(), t)); out_x.append(xs.ravel()[inside]); out_y.append(ys.ravel()[inside])
        out_b.append(np.stack([l1[inside], l2[inside], l3[inside]], 1))
    if not out_t:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0, int), np.zeros((0, 3))
    t, x, y, b = map(np.concatenate, (out_t, out_x, out_y, out_b))
    # one sample per texel (first triangle wins at shared edges)
    key = y * W + x
    _, first = np.unique(key, return_index=True)
    return t[first], x[first], y[first], b[first]


def loop_tris(o, uv_name, faces):
    me = o.data; me.calc_loop_triangles()
    uvl = me.uv_layers[uv_name]
    uvs = np.zeros(len(me.loops) * 2, np.float32); uvl.data.foreach_get('uv', uvs); uvs = uvs.reshape(-1, 2).astype(np.float64)
    co = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3).astype(np.float64)
    M = np.array(o.matrix_world, np.float64); co = co @ M[:3, :3].T + M[:3, 3]
    lt = np.zeros(len(me.loop_triangles) * 3, np.int32); me.loop_triangles.foreach_get('loops', lt); lt = lt.reshape(-1, 3)
    vt = np.zeros(len(me.loop_triangles) * 3, np.int32); me.loop_triangles.foreach_get('vertices', vt); vt = vt.reshape(-1, 3)
    pi = np.zeros(len(me.loop_triangles), np.int32); me.loop_triangles.foreach_get('polygon_index', pi)
    keep = np.isin(pi, faces)
    return uvs[lt[keep]], co[vt[keep]], pi[keep]


class Sampler:
    def __init__(self, views, sheet, mask, solid, tree):
        self.views, self.sheet, self.tree = views, sheet.astype(np.float64), tree
        self.edit = mask[..., 3] == 0
        navy = np.abs(sheet[..., :3].astype(int) - NAVY).max(2) <= 12
        dark = (sheet[..., :3].max(2) <= 15) & (solid[..., :3].max(2) >= 90)
        self.support = self.edit & ~navy & ~dark
        self.rejected_support = int((self.edit & ~self.support).sum())
        self.cams = []
        for v in views:
            Mw = Matrix(v['camera_matrix_world']); inv = Mw.inverted()
            d = np.array(Mw.to_3x3() @ Vector((0, 0, 1)))
            self.cams.append((np.array(inv, np.float64), d / np.linalg.norm(d), v))
        self.view_counts = [0] * len(views)

    def run(self, pos, nrm):
        n = len(pos)
        scores = np.stack([nrm @ d for _, d, _ in self.cams], 1)  # (n, views)
        order = np.argsort(-scores, 1, kind='stable')
        # view0 preference: move view 0 to the front where it is within VIEW0_BAND of the best facing view
        pref = (scores[:, 0] > 0) & (scores[:, 0] >= scores.max(1) - VIEW0_BAND)
        rest = np.array([[v for v in row if v != 0] for row in order[pref]], np.int64).reshape(-1, len(self.cams) - 1)
        order[pref] = np.concatenate([np.zeros((int(pref.sum()), 1), np.int64), rest], 1)
        colors = np.zeros((n, 3)); done = np.zeros(n, bool); src_view = np.full(n, -1)
        for rank in range(len(self.cams)):
            vi = order[:, rank]
            for v, (inv, d, view) in enumerate(self.cams):
                sel = np.flatnonzero(~done & (vi == v) & (scores[np.arange(n), v] > 0))
                if not len(sel):
                    continue
                p = pos[sel]; loc = p @ inv[:3, :3].T + inv[:3, 3]
                c = view['crop']; s = view['ortho_scale']
                px = c['left'] + (.5 + loc[:, 0] / s) * c['width']
                py = c['top'] + (.5 - loc[:, 1] / s) * c['height']
                ix, iy = np.floor(px).astype(int), np.floor(py).astype(int)
                ok = (ix >= c['left']) & (ix < c['left'] + c['width']) & (iy >= c['top']) & (iy < c['top'] + c['height'])
                ok[ok] = self.edit[iy[ok], ix[ok]]
                # bilinear over supported editable pixels inside the tile
                fx, fy = px - .5, py - .5
                x0, y0 = np.floor(fx).astype(int), np.floor(fy).astype(int); ax, ay = fx - x0, fy - y0
                acc = np.zeros((len(sel), 3)); wsum = np.zeros(len(sel))
                for dx, dy, w in ((0, 0, (1 - ax) * (1 - ay)), (1, 0, ax * (1 - ay)), (0, 1, (1 - ax) * ay), (1, 1, ax * ay)):
                    xx = np.clip(x0 + dx, c['left'], c['left'] + c['width'] - 1); yy = np.clip(y0 + dy, c['top'], c['top'] + c['height'] - 1)
                    sup = self.support[yy, xx] & ok
                    acc += self.sheet[yy, xx, :3] * (w * sup)[:, None]; wsum += w * sup
                ok &= wsum > 1e-6
                dvec = Vector(d)
                for k in np.flatnonzero(ok):
                    q = Vector(p[k]); hit, _, _, _ = self.tree.ray_cast(q + dvec * 100000.0, -dvec)
                    if hit is None or (hit - q).length > HIT_TOL:
                        ok[k] = False
                idx = sel[ok]
                colors[idx] = acc[ok] / wsum[ok, None]; done[idx] = True; src_view[idx] = v
                self.view_counts[v] += int(ok.sum())
        return colors, done, src_view


def main():
    assert not OUT.exists(); guard()
    review = json.loads((WORK / 'restored-v1/generation-review.json').read_text())
    assert review['protected_changes'] == 0 and review['protected_identical_to_input']
    for p, d in review['files'].items(): assert sha(p) == d, p
    approval = json.loads((E / 'approval.json').read_text()); assert approval['status'] == 'approved'
    for g, (_, bh, gh, _) in GROUPS.items():
        assert sha(CAND / f'{g}.blend') == bh and sha(CAND / f'{g}.glb') == gh, g
    views = json.loads((E / 'views.json').read_text())['views']
    sheet = rgba(WORK / 'restored-v1/generated-restored.png'); mask = rgba(E / 'mask.png'); solid = rgba(E / 'solid.png')
    atlas0 = rgba(CAND / 'exact-native-stone-atlas.png'); AH, AW = atlas0.shape[:2]
    semantic = rgba(FI / 'semantic-atlas-v3.png')[..., 0] > 127
    layout = json.loads((CAND / 'atlas-layout.json').read_text())
    pend = np.array(Image.open(PEND)); pend = (pend.any(-1) if pend.ndim == 3 else pend) > 0
    tile_id = np.full((AH, AW), -1, np.int64); pend_tex = np.zeros((AH, AW), bool); rects = {}
    for t in layout['tiles']:
        k = (t['ax'], t['ay'], t['w'], t['h'], t['l'], t['t'])
        if k in rects: continue
        rects[k] = len(rects); sl = (slice(t['ay'], t['ay'] + t['h']), slice(t['ax'], t['ax'] + t['w']))
        assert (tile_id[sl] == -1).all(), 'overlapping tiles'
        tile_id[sl] = rects[k]; pend_tex[sl] |= pend[t['t']:t['t'] + t['h'], t['l']:t['l'] + t['w']]
    exact_tex = atlas0[..., 3] > 0
    pending = pend_tex & ~exact_tex
    domain = (tile_id >= 0) & ~exact_tex & ~pending
    assert int(pending.sum()) == 442 and np.array_equal(domain, semantic), 'domain derivation differs from semantic-atlas-v3'
    guard()
    acquire(directory=POOL)
    t0 = time.time()
    try:
        guard()
        bpy.ops.wm.open_mainfile(filepath=str(CAND / 'group-052.blend'))
        s = bpy.context.scene
        for g in ('group-053', 'group-054'):
            with bpy.data.libraries.load(str(CAND / f'{g}.blend'), link=False) as (src, dst):
                dst.objects = [GROUPS[g][0]]
            for o in dst.objects: s.collection.objects.link(o)
        objs = {g: s.objects[n] for g, (n, *_ ) in GROUPS.items()}
        # BVH of the three approved groups (world space)
        V, T = [], []
        for o in objs.values():
            me = o.data; me.calc_loop_triangles(); off = len(V)
            V.extend(o.matrix_world @ v.co for v in me.vertices); T.extend(tuple(off + i for i in t.vertices) for t in me.loop_triangles)
        tree = BVHTree.FromPolygons(V, T, all_triangles=True)
        sampler = Sampler(views, sheet, mask, solid, tree)
        atlas = atlas0.copy(); atlas_prov = np.zeros((AH, AW), np.uint8)  # 0 untouched, 1 generated, 2 residual
        report = dict(groups={}, generated_sheet=str(WORK / 'restored-v1/generated-restored.png'), generated_sheet_sha256=sha(WORK / 'restored-v1/generated-restored.png'),
                      support_rejected_editable_pixels=sampler.rejected_support, hit_tolerance=HIT_TOL)
        inferred = {}
        for g, o in objs.items():
            me = o.data
            names = [sl.material.name for sl in o.material_slots]
            unk = [i for i, n in enumerate(names) if n.startswith(UNKNOWN)]; ex = [i for i, n in enumerate(names) if n.startswith(EXACT)]
            assert len(unk) == 1 and len(ex) == 1, names
            mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
            unk_faces = np.flatnonzero(mi == unk[0]); ex_faces = np.flatnonzero(mi == ex[0])
            assert len(unk_faces) + len(ex_faces) == len(me.polygons)
            fn = np.array([tuple(o.matrix_world.to_3x3().inverted().transposed() @ p.normal) for p in me.polygons], np.float64)
            fn /= np.maximum(np.linalg.norm(fn, axis=1), 1e-12)[:, None]
            render_uv = next(u.name for u in me.uv_layers if u.active_render); assert render_uv != INF_UV
            # A) unknown faces -> new image on 'Inferred surface unwrap'
            S = GROUPS[g][3]
            uv, co, pi = loop_tris(o, INF_UV, unk_faces)
            t, x, y, b = raster(uv, S, S)
            pos = np.einsum('nk,nkc->nc', b, co[t]); nrm = fn[pi[t]]
            col, ok, vsrc = sampler.run(pos, nrm)
            # B) exact faces: domain texels of the atlas (exact on-face texels join the continuation pool)
            uv2, co2, pi2 = loop_tris(o, render_uv, ex_faces)
            t2, x2, y2, b2 = raster(uv2, AW, AH)
            pos2all = np.einsum('nk,nkc->nc', b2, co2[t2])
            on_exact = exact_tex[y2, x2]
            dom = domain[y2, x2]
            pos2, nrm2, x2d, y2d = pos2all[dom], fn[pi2[t2[dom]]], x2[dom], y2[dom]
            col2, ok2, _ = sampler.run(pos2, nrm2)
            # unseen texels: 3D mirror continuation from the pool of supplied + exact texels of this group
            pool_pos = np.concatenate([pos[ok], pos2[ok2], pos2all[on_exact]])
            pool_col = np.concatenate([col[ok], col2[ok2], atlas0[y2[on_exact], x2[on_exact], :3].astype(np.float64)])
            kd = cKDTree(pool_pos)

            def mirror(p):
                if not len(p): return np.zeros((0, 3))
                _, i = kd.query(p); q = pool_pos[i]
                _, j = kd.query(2 * q - p); return pool_col[j]
            col[~ok] = mirror(pos[~ok]); col2[~ok2] = mirror(pos2[~ok2])
            img = np.zeros((S, S, 3)); prov = np.zeros((S, S), np.uint8); cover = np.zeros((S, S), bool)
            cover[y, x] = True; img[y, x] = col; prov[y[ok], x[ok]] = 1; prov[y[~ok], x[~ok]] = 2
            _, (iy, ix) = distance_transform_edt(~cover, return_indices=True)
            pad = binary_dilation(cover, iterations=PAD) & ~cover
            img[pad] = img[iy[pad], ix[pad]]; prov[pad] = 3
            inferred[g] = img
            Image.fromarray(np.dstack([np.clip(np.round(img), 0, 255).astype(np.uint8), np.full((S, S), 255, np.uint8)])).save(WORK / f'tmp-inferred-{g}.png')
            Image.fromarray(prov * 80).save(WORK / f'tmp-inferred-provenance-{g}.png')
            atlas[y2d, x2d, :3] = np.clip(np.round(col2), 0, 255).astype(np.uint8); atlas[y2d, x2d, 3] = 255
            atlas_prov[y2d[ok2], x2d[ok2]] = 1; atlas_prov[y2d[~ok2], x2d[~ok2]] = 4
            report['groups'][g] = dict(object=o.name, inferred_image_size=S, unknown_faces=len(unk_faces), exact_faces=len(ex_faces),
                                       inferred_covered_texels=int(cover.sum()), inferred_generated_texels=int(ok.sum()),
                                       inferred_unseen_mirror_continuation_texels=int((~ok).sum()), inferred_padding_texels=int(pad.sum()),
                                       atlas_domain_texels_on_faces=int(len(x2d)), atlas_domain_generated_texels=int(ok2.sum()),
                                       atlas_domain_unseen_mirror_continuation_texels=int((~ok2).sum()),
                                       continuation_pool=int(len(pool_pos)), render_uv=render_uv)
            guard()
        # atlas residual: domain texels not generated <- nearest generated-or-exact texel inside the same tile
        have = (atlas_prov == 1) | (atlas_prov == 4) | exact_tex
        rest = domain & (atlas_prov == 0)
        residual_from = 0; untouched = 0
        boxes = find_objects(tile_id + 1)
        for k in np.unique(tile_id[rest]):
            y0, y1, x0, x1 = boxes[k][0].start, boxes[k][0].stop, boxes[k][1].start, boxes[k][1].stop
            hv = have[y0:y1, x0:x1]; rs = rest[y0:y1, x0:x1]
            if not hv.any():
                untouched += int(rs.sum()); continue
            _, (iy, ix) = distance_transform_edt(~hv, return_indices=True)
            blk = atlas[y0:y1, x0:x1]
            blk[rs, :3] = blk[iy[rs], ix[rs], :3]; blk[rs, 3] = 255
            atlas_prov[y0:y1, x0:x1][rs] = 2; residual_from += int(rs.sum())
        # hard verification of the exact atlas contract
        assert np.array_equal(atlas[exact_tex], atlas0[exact_tex]), 'exact texel changed'
        assert np.array_equal(atlas[pending], atlas0[pending]), 'pending texel changed'
        changed = (atlas != atlas0).any(-1)
        assert not (changed & ~domain).any(), 'non-domain texel written'
        report['atlas'] = dict(size=[AW, AH], exact_texels=int(exact_tex.sum()), pending_texels=int(pending.sum()), domain_texels=int(domain.sum()),
                               domain_generated=int((atlas_prov == 1).sum()), domain_on_face_mirror_continuation=int((atlas_prov == 4).sum()), domain_off_face_nearest_in_tile=residual_from,
                               domain_left_unfilled_no_tile_source=untouched, changed_texels=int(changed.sum()),
                               exact_rgba_identical=True, pending_rgba_identical=True, writes_only_domain=True)
        report['view_counts'] = sampler.view_counts
        OUT.mkdir()
        Image.fromarray(atlas).save(OUT / 'exact-source-atlas-domain-filled.png')
        Image.fromarray(atlas_prov * 60).save(OUT / 'atlas-fill-provenance.png')
        for g in GROUPS:
            (WORK / f'tmp-inferred-{g}.png').rename(OUT / f'inferred-stone-{g}.png')
            (WORK / f'tmp-inferred-provenance-{g}.png').rename(OUT / f'inferred-provenance-{g}.png')
        back = rgba(OUT / 'exact-source-atlas-domain-filled.png')
        assert np.array_equal(back[exact_tex], atlas0[exact_tex]) and np.array_equal(back[pending], atlas0[pending])
        # build per-group candidate masters
        for g, (name, bh, gh, S) in GROUPS.items():
            guard()
            bpy.ops.wm.open_mainfile(filepath=str(CAND / f'{g}.blend'))
            o = bpy.data.objects[name]; before = geometry(o)
            exact_mat = next(sl.material for sl in o.material_slots if sl.material.name.startswith(EXACT))
            unk_slot = next(i for i, sl in enumerate(o.material_slots) if sl.material.name.startswith(UNKNOWN))
            tex = [n for n in exact_mat.node_tree.nodes if n.type == 'TEX_IMAGE']; assert len(tex) == 1; tex = tex[0]
            orig = tex.image; assert orig.packed_file is not None and tuple(orig.size) == (AW, AH)
            opx = np.asarray(orig.pixels[:], np.float32).reshape(AH, AW, 4)[::-1]
            assert np.array_equal(np.round(opx * 255).astype(np.uint8), atlas0), 'packed atlas differs from approved PNG'
            new_atlas = bpy.data.images.load(str((OUT / 'exact-source-atlas-domain-filled.png').resolve()), check_existing=False)
            new_atlas.name = 'Exact-source stone atlas (fill-domain texels completed)'
            new_atlas.colorspace_settings.name = orig.colorspace_settings.name; new_atlas.alpha_mode = orig.alpha_mode; new_atlas.pack()
            new_atlas.filepath = ''
            orig.use_fake_user = True
            tex.image = new_atlas
            inf_img = bpy.data.images.load(str((OUT / f'inferred-stone-{g}.png').resolve()), check_existing=False)
            inf_img.name = f'Inferred bank stone fill {g}'; inf_img.colorspace_settings.name = orig.colorspace_settings.name; inf_img.pack(); inf_img.filepath = ''
            fill = exact_mat.copy(); fill.name = f'Inferred bank stone fill {g} (appearance candidate)'
            ft = next(n for n in fill.node_tree.nodes if n.type == 'TEX_IMAGE'); ft.image = inf_img; ft.interpolation = 'Linear'
            uvn = fill.node_tree.nodes.new('ShaderNodeUVMap'); uvn.uv_map = INF_UV
            fill.node_tree.links.new(uvn.outputs['UV'], ft.inputs['Vector'])
            old_unknown = o.material_slots[unk_slot].material
            o.material_slots[unk_slot].material = fill
            old_unknown.use_fake_user = True
            o['appearance_status'] = 'appearance candidate (unapproved): unknown faces filled from approved bank fill input; exact atlas alpha>0 + 442 pending texels byte-exact'
            after = geometry(o)
            assert before == after, 'geometry/UV changed'
            # exact atlas in the master
            npx = np.round(np.asarray(new_atlas.pixels[:], np.float32).reshape(AH, AW, 4)[::-1] * 255).astype(np.uint8)
            assert np.array_equal(npx, atlas), 'packed filled atlas differs'
            bpy.context.preferences.filepaths.save_version = 0
            bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f'{g}.blend'), compress=True)
            for ob in bpy.context.scene.objects: ob.select_set(ob.name == name)
            bpy.ops.export_scene.gltf(filepath=str(OUT / f'{g}.glb'), export_format='GLB', use_selection=True,
                                      export_apply=False, export_yup=True, export_extras=True)
            report['groups'][g].update(geometry=after, geometry_identical_to_approved_master=True, approved_master=str(CAND / f'{g}.blend'),
                                       approved_master_sha256=bh, approved_glb_sha256=gh, fill_material=fill.name,
                                       fill_interpolation='Linear', exact_interpolation=tex.interpolation)
        report['seconds'] = round(time.time() - t0, 1)
        report['rules'] = __doc__
        (OUT / 'bake-report.json').write_text(json.dumps(report, indent=1) + '\n')
        print('BAKE_OK', json.dumps({g: {k: v for k, v in r.items() if k not in ('geometry',)} for g, r in report['groups'].items()}), json.dumps(report['atlas']), report['view_counts'], flush=True)
        guard()
    finally:
        release()


if __name__ == '__main__':
    main()

"""Bake the five root-approved oct24 bank fills (private candidates; Blender, one shared render slot, prlimit 8 GiB).

run via ../bank_appearance_oct23_v1/run_blender.sh bake.py

Per-texel rules = bank_appearance_oct23_v1/bake_v2.py (its Sampler / raster / loop_tris are imported unchanged):
candidate views ordered by facing cosine with view-0 preference; a view supplies a texel when its projected pixel is
editable (mask alpha 0), its bilinear footprint has supported editable pixels and the texel is the view's first hit
(BVH of the object rendered in that tile); texels no view supplies take the 3D mirror continuation of the pool.

053/054 closure (masters = bank-appearance-oct23-v1/candidates-v2, the unapproved appearance candidates):
  target texels = semantic/inferred-closure-group-05X.png (inferred image) and semantic/atlas-closure.png (shared
  filled atlas) on the group's faces; only these are rewritten (sampled from the group's own four tiles, BVH = the
  group alone), the continuation pool is the new samples + every non-target texel of the group (first-generation
  inferred texels, exact and filled atlas texels). Padding texels of the target set are re-dilated. Everything else
  stays byte-identical to candidates-v2 (verified), so exact-source alpha > 0 texels and the 442 pending texels stay
  byte-identical to the approved atlas.
094-097 (masters = the approved geometry masters, gallery-v9 / gallery-v8): every face (provisional neutral stone)
  gets a NEW 1024 image on UV layer 'Inferred surface unwrap', sampled from all eight tiles (BVH = the mass alone).
  Material 'Inferred bank stone fill group-09X (appearance candidate)' (Principled base colour, UV map node) replaces
  the provisional material; the provisional and unused materials are kept as fake users.
Writes <work>/candidates-v1/: group-0XX.blend + .glb, images, provenance PNGs (inferred: 80 generated, 160 mirror,
240 padding, 255 kept; atlas: 60 generated, 240 mirror, 255 kept), bake-report.json. Geometry and UVs identical to
the masters (hash of positions, loops, materials, smoothing, all UV layers).
"""
import sys, json, hashlib, shutil, time, importlib.util
from pathlib import Path
import bpy
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
from scipy.ndimage import distance_transform_edt, binary_dilation
from mathutils.bvhtree import BVHTree

WT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(WT / 'level-editor/refinement'))
from render_slots import acquire, release
spec = importlib.util.spec_from_file_location('bake_v2', Path(__file__).resolve().parents[1] / 'bank_appearance_oct23_v1/bake_v2.py')
B2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B2)
POOL = B2.POOL
L = WT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
REV = L / 'bank-geometry-revision-oct21-v1'
APP = L / 'bank-appearance-oct23-v1/candidates-v2'
FI = L / 'bank-appearance-fill-input-oct24-v1'
WORK = L / 'bank-appearance-oct24-v1'
OUT = WORK / 'candidates-v1'
INF_UV = 'Inferred surface unwrap'
ATLAS_NAME = 'Exact-source stone atlas (fill-domain texels completed)'
PAD = 4
MASS_SIZE = 1024
CLOSURE = {'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54'}
MASSES = {'group-094': ('building-094.001', REV / 'candidates-v9/group-094.blend'), 'group-095': ('building-095.001', REV / 'candidates-v9/group-095.blend'),
          'group-096': ('building-096.001', REV / 'candidates-v9/group-096.blend'), 'group-097': ('building-097.001', REV / 'candidates-v8/group-097.blend')}


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def rgba(p): return np.array(Image.open(p).convert('RGBA'))


def image_pixels(img):
    W, H = img.size
    return np.round(np.asarray(img.pixels[:], np.float32).reshape(H, W, 4)[::-1] * 255).astype(np.uint8)


def card_inputs(key):
    D = WORK / key
    E = D / 'experiment'
    review = json.loads((D / 'restored-v1/generation-review.json').read_text())
    assert review['protected_changes'] == 0 and review['protected_identical_to_input']
    for p, d in review['files'].items():
        assert sha(p) == d, p
    assert json.loads((E / 'approval.json').read_text())['status'] == 'approved'
    return (json.loads((E / 'views.json').read_text())['views'], rgba(D / 'restored-v1/generated-restored.png'), rgba(E / 'mask.png'),
            rgba(E / 'solid.png'), str(D / 'restored-v1/generated-restored.png'))


def bvh(o):
    me = o.data
    me.calc_loop_triangles()
    V = [o.matrix_world @ v.co for v in me.vertices]
    T = [tuple(t.vertices) for t in me.loop_triangles]
    return BVHTree.FromPolygons(V, T, all_triangles=True)


def face_normals(o):
    fn = np.array([tuple(o.matrix_world.to_3x3().inverted().transposed() @ p.normal) for p in o.data.polygons], np.float64)
    return fn / np.maximum(np.linalg.norm(fn, axis=1), 1e-12)[:, None]


def save_rgba(arr, path):
    Image.fromarray(arr).save(path)
    assert np.array_equal(rgba(path), arr)


def pad_image(img, cover, extra=None):
    """Padding PAD texels around `cover` from the nearest covered texel; only where `extra` (if given) allows."""
    _, (iy, ix) = distance_transform_edt(~cover, return_indices=True)
    pad = binary_dilation(cover, iterations=PAD) & ~cover
    if extra is not None:
        pad &= extra
    img[pad] = img[iy[pad], ix[pad]]
    return pad


def bake_closure(report):
    views, sheet, mask, solid, sheet_path = card_inputs('053-054-closure')
    atlas0 = rgba(APP / 'exact-source-atlas-domain-filled.png')
    approved_atlas = rgba(REV / 'candidates-v6/exact-native-stone-atlas.png')
    AH, AW = atlas0.shape[:2]
    atlas_target = rgba(FI / 'semantic/atlas-closure.png')[..., 0] > 127
    exact_tex = approved_atlas[..., 3] > 0
    assert not (atlas_target & exact_tex).any(), 'closure target overlaps exact texels'
    atlas = atlas0.copy()
    atlas_prov = np.full((AH, AW), 255, np.uint8)
    imgs = {}
    for g, name in CLOSURE.items():
        bpy.ops.wm.open_mainfile(filepath=str(APP / f'{g}.blend'))
        o = bpy.data.objects[name]
        before = B2.geometry(o)
        me = o.data
        slots = [sl.material for sl in o.material_slots]
        fill_i = next(i for i, m in enumerate(slots) if m.name.startswith('Inferred bank stone fill'))
        ex_i = next(i for i, m in enumerate(slots) if m.name.startswith(B2.EXACT))
        mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
        inf_faces, ex_faces = np.flatnonzero(mi == fill_i), np.flatnonzero(mi == ex_i)
        assert len(inf_faces) + len(ex_faces) == len(me.polygons)
        inf_png = rgba(APP / f'inferred-stone-{g}.png')
        S = inf_png.shape[0]
        packed = image_pixels(next(n for n in slots[fill_i].node_tree.nodes if n.type == 'TEX_IMAGE').image)
        assert np.array_equal(packed, inf_png), 'packed inferred image differs from candidates-v2 png ' + g
        assert np.array_equal(image_pixels(next(n for n in slots[ex_i].node_tree.nodes if n.type == 'TEX_IMAGE').image), atlas0), 'packed atlas ' + g
        inf_target = rgba(FI / f'semantic/inferred-closure-{g}.png')[..., 0] > 127
        prov_old = np.array(Image.open(APP / f'inferred-provenance-{g}.png'))
        fn = face_normals(o)
        render_uv = next(u.name for u in me.uv_layers if u.active_render)
        sub = [v for v in views if v['object'] == name]
        assert len(sub) == 4
        sampler = B2.Sampler(sub, sheet, mask, solid, bvh(o))
        # inferred texels on faces
        uv, co, pi = B2.loop_tris(o, INF_UV, inf_faces)
        t, x, y, b = B2.raster(uv, S, S)
        pos = np.einsum('nk,nkc->nc', b, co[t]); nrm = fn[pi[t]]
        tgt = inf_target[y, x]
        col, ok, _ = sampler.run(pos[tgt], nrm[tgt])
        # atlas texels of this group's exact faces
        uv2, co2, pi2 = B2.loop_tris(o, render_uv, ex_faces)
        t2, x2, y2, b2 = B2.raster(uv2, AW, AH)
        pos2 = np.einsum('nk,nkc->nc', b2, co2[t2]); nrm2 = fn[pi2[t2]]
        tgt2 = atlas_target[y2, x2]
        col2, ok2, _ = sampler.run(pos2[tgt2], nrm2[tgt2])
        # continuation pool: new samples + every kept texel of this group (inferred and atlas)
        keep_inf = ~tgt
        keep_at = ~tgt2 & (atlas0[y2, x2, 3] > 0)
        pool_pos = np.concatenate([pos[tgt][ok], pos2[tgt2][ok2], pos[keep_inf], pos2[keep_at]])
        pool_col = np.concatenate([col[ok], col2[ok2], inf_png[y[keep_inf], x[keep_inf], :3].astype(float), atlas0[y2[keep_at], x2[keep_at], :3].astype(float)])
        kd = cKDTree(pool_pos)

        def mirror(p):
            if not len(p): return np.zeros((0, 3))
            _, i = kd.query(p); q = pool_pos[i]
            _, j = kd.query(2 * q - p); return pool_col[j]
        col[~ok] = mirror(pos[tgt][~ok]); col2[~ok2] = mirror(pos2[tgt2][~ok2])
        img = inf_png.copy()
        prov = np.full((S, S), 255, np.uint8)
        ty, tx = y[tgt], x[tgt]
        img[ty, tx, :3] = np.clip(np.round(col), 0, 255).astype(np.uint8)
        prov[ty[ok], tx[ok]] = 80; prov[ty[~ok], tx[~ok]] = 160
        cover = np.zeros((S, S), bool); cover[y, x] = True
        # re-dilate padding only for padding texels that belong to the target set
        pad_region = inf_target & ~cover
        f = img[..., :3].copy()
        padded = pad_image(f, cover, pad_region)
        img[padded, :3] = f[padded]
        prov[padded] = 240
        changed = (img != inf_png).any(-1)
        assert not (changed & ~inf_target).any(), 'inferred texel outside the closure target written ' + g
        imgs[g] = (img, prov)
        a_y, a_x = y2[tgt2], x2[tgt2]
        atlas[a_y, a_x, :3] = np.clip(np.round(col2), 0, 255).astype(np.uint8); atlas[a_y, a_x, 3] = 255
        atlas_prov[a_y[ok2], a_x[ok2]] = 60; atlas_prov[a_y[~ok2], a_x[~ok2]] = 240
        report['groups'][g] = dict(object=name, master=str(APP / f'{g}.blend'), master_sha256=sha(APP / f'{g}.blend'), inferred_image_size=S,
                                   target_inferred_texels_on_faces=int(tgt.sum()), inferred_generated=int(ok.sum()), inferred_mirror=int((~ok).sum()),
                                   inferred_padding_redilated=int(padded.sum()), target_atlas_texels_on_faces=int(tgt2.sum()),
                                   atlas_generated=int(ok2.sum()), atlas_mirror=int((~ok2).sum()), view_counts=sampler.view_counts,
                                   geometry_before=before, generated_sheet=sheet_path, generated_sheet_sha256=sha(sheet_path),
                                   first_generation_texels_kept=int(((prov_old == 80) & ~inf_target).sum()))
    changed = (atlas != atlas0).any(-1)
    assert not (changed & ~atlas_target).any(), 'atlas texel outside the closure target written'
    assert np.array_equal(atlas[exact_tex], approved_atlas[exact_tex]), 'exact texel changed'
    pend = (approved_atlas[..., 3] == 0) & (atlas0 == approved_atlas).all(-1) & ~atlas_target
    report['atlas'] = dict(changed_texels=int(changed.sum()), target_texels=int(atlas_target.sum()), exact_alpha_gt0_identical_to_approved=True,
                           untouched_outside_target_identical_to_candidates_v2=True, approved_atlas=str(REV / 'candidates-v6/exact-native-stone-atlas.png'),
                           candidates_v2_atlas=str(APP / 'exact-source-atlas-domain-filled.png'))
    OUT.mkdir()
    save_rgba(atlas, OUT / 'exact-source-atlas-closure-filled.png')
    Image.fromarray(atlas_prov).save(OUT / 'atlas-closure-provenance.png')
    for g, name in CLOSURE.items():
        img, prov = imgs[g]
        save_rgba(img, OUT / f'inferred-stone-{g}.png')
        Image.fromarray(prov).save(OUT / f'inferred-provenance-{g}.png')
        bpy.ops.wm.open_mainfile(filepath=str(APP / f'{g}.blend'))
        o = bpy.data.objects[name]
        slots = [sl.material for sl in o.material_slots]
        fill = next(m for m in slots if m.name.startswith('Inferred bank stone fill'))
        exm = next(m for m in slots if m.name.startswith(B2.EXACT))
        for mat, path, nm in ((fill, OUT / f'inferred-stone-{g}.png', f'Inferred bank stone fill {g}'),
                              (exm, OUT / 'exact-source-atlas-closure-filled.png', 'Exact-source stone atlas (closure texels completed)')):
            tex = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE')
            old = tex.image
            new = bpy.data.images.load(str(path.resolve()), check_existing=False)
            new.name = nm; new.colorspace_settings.name = old.colorspace_settings.name; new.alpha_mode = old.alpha_mode
            new.pack(); new.filepath = ''
            old.use_fake_user = True
            tex.image = new
            assert np.array_equal(image_pixels(new), rgba(path)), 'packed ' + nm
        o['appearance_status'] = ('appearance candidate (unapproved): first fill (bank-appearance-oct23-v1) kept on the faces it generated; the back/side '
                                  'closure re-filled from the root-approved 053/054 closure input; exact atlas alpha>0 + 442 pending texels byte-exact')
        after = B2.geometry(o)
        assert after == report['groups'][g]['geometry_before'], 'geometry/UV changed ' + g
        export(o, g)
        report['groups'][g].update(geometry_identical_to_master=True, geometry=after)


def bake_mass(g, name, master, report):
    views, sheet, mask, solid, sheet_path = card_inputs(g)
    bpy.ops.wm.open_mainfile(filepath=str(master))
    o = bpy.data.objects[name]
    before = B2.geometry(o)
    me = o.data
    mi = np.zeros(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi)
    prov_slot = next(i for i, sl in enumerate(o.material_slots) if sl.material.name.startswith('Provisional neutral stone'))
    assert (mi == prov_slot).all(), 'context mass faces must all carry the provisional material'
    S = MASS_SIZE
    fn = face_normals(o)
    faces = np.arange(len(me.polygons))
    sampler = B2.Sampler(views, sheet, mask, solid, bvh(o))
    uv, co, pi = B2.loop_tris(o, INF_UV, faces)
    t, x, y, b = B2.raster(uv, S, S)
    pos = np.einsum('nk,nkc->nc', b, co[t]); nrm = fn[pi[t]]
    col, ok, _ = sampler.run(pos, nrm)
    kd = cKDTree(pos[ok]); pcol = col[ok]
    if (~ok).any():
        _, i = kd.query(pos[~ok]); q = pos[ok][i]
        _, j = kd.query(2 * q - pos[~ok]); col[~ok] = pcol[j]
    img = np.zeros((S, S, 3)); prov = np.zeros((S, S), np.uint8); cover = np.zeros((S, S), bool)
    cover[y, x] = True; img[y, x] = col; prov[y[ok], x[ok]] = 80; prov[y[~ok], x[~ok]] = 160
    padded = pad_image(img, cover)
    prov[padded] = 240
    arr = np.dstack([np.clip(np.round(img), 0, 255).astype(np.uint8), np.full((S, S), 255, np.uint8)])
    save_rgba(arr, OUT / f'inferred-stone-{g}.png')
    Image.fromarray(prov).save(OUT / f'inferred-provenance-{g}.png')
    inf = bpy.data.images.load(str((OUT / f'inferred-stone-{g}.png').resolve()), check_existing=False)
    inf.name = f'Inferred bank stone fill {g}'; inf.pack(); inf.filepath = ''
    old = o.material_slots[prov_slot].material
    mat = bpy.data.materials.new(f'Inferred bank stone fill {g} (appearance candidate)')
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    bsdf.inputs['Roughness'].default_value = 0.9
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = inf; tex.interpolation = 'Linear'
    uvn = nt.nodes.new('ShaderNodeUVMap'); uvn.uv_map = INF_UV
    nt.links.new(uvn.outputs['UV'], tex.inputs['Vector'])
    nt.links.new(tex.outputs['Color'], bsdf.inputs['Base Color'])
    old.use_fake_user = True
    o.material_slots[prov_slot].material = mat
    o['appearance_status'] = 'appearance candidate (unapproved): whole surface filled from the root-approved fill input'
    after = B2.geometry(o)
    assert after == before, 'geometry/UV changed ' + g
    assert np.array_equal(image_pixels(inf), arr)
    export(o, g)
    report['groups'][g] = dict(object=name, master=str(master), master_sha256=sha(master), inferred_image_size=S, covered_texels=int(cover.sum()),
                               generated_texels=int(ok.sum()), mirror_continuation_texels=int((~ok).sum()), padding_texels=int(padded.sum()),
                               view_counts=sampler.view_counts, generated_sheet=sheet_path, generated_sheet_sha256=sha(sheet_path),
                               geometry=after, geometry_identical_to_master=True, fill_material=mat.name)


def export(o, g):
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f'{g}.blend'), compress=True)
    for ob in bpy.context.scene.objects:
        ob.select_set(ob == o)
    bpy.ops.export_scene.gltf(filepath=str(OUT / f'{g}.glb'), export_format='GLB', use_selection=True, export_apply=False,
                              export_yup=True, export_extras=True)


def main():
    assert not OUT.exists()
    B2.guard()
    acquire(directory=POOL)
    t0 = time.time()
    try:
        B2.guard()
        report = {'groups': {}, 'rules': __doc__}
        bake_closure(report)
        for g, (name, master) in MASSES.items():
            B2.guard()
            bake_mass(g, name, master, report)
        report['seconds'] = round(time.time() - t0, 1)
        report['files'] = {p.name: sha(p) for p in sorted(OUT.iterdir()) if p.is_file()}
        (OUT / 'bake-report.json').write_text(json.dumps(report, indent=1) + '\n')
        print('BAKE_OK', json.dumps({g: {k: v for k, v in r.items() if k not in ('geometry', 'geometry_before')} for g, r in report['groups'].items()}),
              json.dumps(report['atlas']), flush=True)
    finally:
        release()


if __name__ == '__main__':
    main()

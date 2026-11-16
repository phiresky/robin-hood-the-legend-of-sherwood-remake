"""Write the bank geometry candidates into Blender masters and GLBs (approved worker never written).

Arguments after ``--``: approved_worker.blend stage_dir out_dir pool

* opens the approved worker, replaces each of the seven mesh datablocks with the staged
  candidate (world positions -> object local, face order and corner UVs from the stage),
  keeps the packed exact-source atlas material untouched, assigns staged materials
  (0 unclassified inferred surface, 1 exact-source atlas), smooth-shades only inferred faces, and
  adds a second UV layer 'Inferred surface unwrap' (smart projection of inferred faces only; the
  active/render layer keeps the exact projection UVs);
* relaxed sparse exact-source faces become several sub-faces sharing the parent's tile rectangle;
* writes combined.blend (all seven groups + review cameras/sun), one editable master per group
  (group-XXX.blend: that object, its materials, cameras, sun), one GLB per group, and
  atlas-layout.json re-indexed to the candidate face ids (tile rectangles byte-identical).
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
import bmesh
import numpy as np
from mathutils import Matrix

worker, stage, out, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
pin = sha(worker)
GROUPS = {'group-052': 'Candidate bank 52', 'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54',
          'group-094': 'building-094.001', 'group-095': 'building-095.001', 'group-096': 'building-096.001',
          'group-097': 'building-097.001'}
UNKNOWN = 'Unclassified inferred bank surface'
EXACT = 'Private exact-source stone atlas'


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert sha(worker) == pin


def stage_mesh(name):
    z = np.load(stage / (name.replace(' ', '-').replace('.001', '') + '.npz'), allow_pickle=True)
    smooth = z['SMOOTH'] if 'SMOOTH' in z.files else None
    return z['V'], [list(map(int, f)) for f in z['F']], [np.asarray(u, float) for u in z['UV']], z['MAT'], z['ORIG'], smooth


guard()
acquire(directory=pool)
try:
    guard()
    bpy.ops.wm.open_mainfile(filepath=str(worker.resolve()))
    scene = bpy.context.scene
    layout = json.loads((worker.parent / 'atlas-layout.json').read_text())
    mat_unknown = bpy.data.materials[UNKNOWN]
    mat_exact = bpy.data.materials[EXACT]
    exact_image = next(n for n in mat_exact.node_tree.nodes if n.type == 'TEX_IMAGE').image
    exact_pixels_before = hashlib.sha256(np.array(exact_image.pixels[:], np.float32).tobytes()).hexdigest()
    face_map = {}
    report = {'model_sha256_source': pin, 'objects': {}}
    for gid, name in GROUPS.items():
        o = scene.objects[name]
        Vw, F, UV, MAT, ORIG, SMOOTH = stage_mesh(name)
        inv = o.matrix_world.inverted()
        Vl = [tuple(inv @ __import__('mathutils').Vector(v)) for v in Vw]
        me = bpy.data.meshes.new(name + ' geometry revision oct21')
        me.from_pydata(Vl, [], F)
        me.update(calc_edges=True)
        assert len(me.polygons) == len(F), (name, len(me.polygons), len(F))
        for i, p in enumerate(me.polygons):
            assert list(p.vertices) == F[i], ('face order changed', name, i)
        # materials: keep the object's slot list, ensure both review materials exist
        mats = [s.material for s in o.material_slots]
        old = o.data
        o.data = me
        me.materials.clear()
        for m in (mat_unknown, mat_exact):
            me.materials.append(m)
        if (MAT == 2).any():
            # provisional neutral stone for rebuilt context masses: appearance is a separate,
            # pending scope (this is not a texture)
            prov = bpy.data.materials.get('Provisional neutral stone (appearance pending)')
            if prov is None:
                prov = bpy.data.materials.new('Provisional neutral stone (appearance pending)')
                prov.use_nodes = True
                bsdf = next(n for n in prov.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
                bsdf.inputs['Base Color'].default_value = (0.36, 0.33, 0.29, 1.0)
                bsdf.inputs['Roughness'].default_value = 0.9
            me.materials.append(prov)
        mi = np.array([int(MAT[i]) if MAT[i] in (1, 2) else 0 for i in range(len(F))], np.int32)
        me.polygons.foreach_set('material_index', mi.tolist())
        uvname = old.uv_layers.active.name if old.uv_layers.active else 'UVMap'
        uvl = me.uv_layers.new(name=uvname)
        flat = np.concatenate([UV[i] for i in range(len(F))]).astype(np.float64)
        uvl.data.foreach_set('uv', flat.ravel())
        me.uv_layers.active = uvl
        uvl.active_render = True
        # smooth shading only on revised inferred surface; an unchanged group keeps its flat faces
        unchanged = bool((ORIG == np.arange(len(F))).all()) and len(F) == len(old.polygons)
        smooth = np.array([MAT[i] == 0 and not unchanged for i in range(len(F))], bool)
        if SMOOTH is not None:
            smooth = np.asarray(SMOOTH, bool)
        me.polygons.foreach_set('use_smooth', smooth.tolist())
        # second UV layer: smart projection of the inferred faces only
        inf = me.uv_layers.new(name='Inferred surface unwrap')
        bpy.context.view_layer.objects.active = o
        for ob in scene.objects:
            ob.select_set(ob == o)
        me.uv_layers.active = inf
        assert me.uv_layers.active.name == 'Inferred surface unwrap'
        bpy.ops.object.mode_set(mode='EDIT')
        bm = bmesh.from_edit_mesh(me)
        for f in bm.faces:
            f.select = bool(mi[f.index] != 1)
        bmesh.update_edit_mesh(me)
        bpy.ops.uv.smart_project(angle_limit=1.15192, island_margin=0.002, scale_to_bounds=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        # layer references do not survive the edit-mode round trip: rebind by name
        me.uv_layers.active = me.uv_layers[uvname]
        me.uv_layers[uvname].active_render = True
        assert me.uv_layers.active.name == uvname and me.uv_layers[uvname].active_render
        # recheck exact corner UVs after the edit-mode round trip
        got = np.zeros(len(me.loops) * 2)
        me.uv_layers[uvname].data.foreach_get('uv', got)
        got = got.reshape(-1, 2)
        ls = np.zeros(len(me.polygons), np.int64)
        me.polygons.foreach_get('loop_start', ls)
        err = 0
        for i in np.nonzero(MAT == 1)[0]:
            if not np.allclose(got[ls[i]:ls[i] + len(F[i])], UV[i], atol=0, rtol=0):
                if not np.array_equal(got[ls[i]:ls[i] + len(F[i])].astype(np.float32), UV[i].astype(np.float32)):
                    err += 1
        o['geometry_revision'] = 'bank-geometry-revision-oct21-v1 candidate (unapproved)'
        o['appearance_status'] = ('exact-source atlas faces unchanged; all other faces unclassified inferred surface'
                                  if gid in ('group-052', 'group-053', 'group-054') else
                                  'rebuilt retained-context mass; baseline projection atlas not carried over; unclassified inferred surface')
        bpy.data.meshes.remove(old) if old.users == 0 else None
        for i, orig in enumerate(ORIG):
            if MAT[i] == 1:
                face_map.setdefault((name, int(orig)), []).append(i)
        report['objects'][name] = {'group': gid, 'vertices': len(me.vertices), 'faces': len(me.polygons),
                                   'exact_source_faces': int((MAT == 1).sum()), 'exact_uv_mismatch_faces': err,
                                   'previous_material_slots': [m.name if m else None for m in mats]}
        assert err == 0, (name, err)
        guard()
    exact_pixels_after = hashlib.sha256(np.array(exact_image.pixels[:], np.float32).tobytes()).hexdigest()
    assert exact_pixels_before == exact_pixels_after
    unused_atlas = bpy.data.materials.get('atlas')
    out.mkdir(parents=True)
    tiles = []
    for t in layout['tiles']:
        # a relaxed sparse exact-source face is split into sub-faces: one layout row per sub-face,
        # all with the parent's unchanged tile rectangle
        for i in face_map[(t['name'], t['face'])]:
            r = dict(t)
            r['face'] = i
            r['approved_worker_face'] = t['face']
            tiles.append(r)
    (out / 'atlas-layout.json').write_text(json.dumps({'size': layout['size'], 'tiles': tiles}) + '\n')
    shutil.copyfile(worker.parent / 'exact-native-stone-atlas.png', out / 'exact-native-stone-atlas.png')
    bpy.ops.wm.save_as_mainfile(filepath=str(out / 'combined.blend'), compress=True)
    report['combined_blend'] = str(out / 'combined.blend')
    # per-group masters and GLBs
    for gid, name in GROUPS.items():
        bpy.ops.wm.open_mainfile(filepath=str(out / 'combined.blend'))
        sc = bpy.context.scene
        for ob in list(sc.objects):
            if ob.type == 'MESH' and ob.name != name:
                bpy.data.objects.remove(ob, do_unlink=True)
        bpy.ops.outliner.orphans_purge(do_recursive=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{gid}.blend'), compress=True)
        for ob in sc.objects:
            ob.select_set(ob.name == name)
        bpy.ops.export_scene.gltf(filepath=str(out / f'{gid}.glb'), export_format='GLB', use_selection=True,
                                  export_apply=False, export_yup=True, export_extras=True)
        report['objects'][name]['blend'] = str(out / f'{gid}.blend')
        report['objects'][name]['glb'] = str(out / f'{gid}.glb')
        guard()
    report['files'] = {p.name: sha(p) for p in sorted(out.iterdir()) if p.is_file()}
    (out / 'build-report.json').write_text(json.dumps(report, indent=1) + '\n')
    guard()
finally:
    release()

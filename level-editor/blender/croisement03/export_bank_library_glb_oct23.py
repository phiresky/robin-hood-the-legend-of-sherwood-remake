"""Export the user-approved bank geometry (052/053/054, gallery-v6) to library-shaped GLBs.

Arguments after ``--``: candidates_dir out_dir pool

Mirrors the installed library structure of these rows: scene 'default'; node 'map' (rotation
-90 deg about X, Y-up wrapper) > 'group-0NN' (extras asset_group) > mesh node 'building-0NN' (extras
source_obstacle); vertices local to the installed placement origin (source_origin_scene); unlit
materials (KHR_materials_unlit). Exact-source faces use the packed exact atlas with nearest
sampling (PNG, lossless); unclassified faces use a neutral unlit colour (appearance pending,
separate scope). The candidate blends are hash-guarded and never saved.
"""
import sys, json, math, struct, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Matrix

cand, out, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out.exists(), out
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
GROUPS = {'052': ('Candidate bank 52', [379.0, -558.0, 0.0]), '053': ('Candidate bank 53', [165.0, -665.0, 0.0]),
          '054': ('Candidate bank 54', [352.0, -720.0, 0.0])}
UNKNOWN_RGB = (0.42, 0.40, 0.37)


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'


def unlit(name, image=None, rgb=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    lp = nt.nodes.new('ShaderNodeLightPath')
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(lp.outputs['Is Camera Ray'], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], o.inputs['Surface'])
    if image is not None:
        tex = nt.nodes.new('ShaderNodeTexImage')
        tex.image = image
        tex.interpolation = 'Closest'
        nt.links.new(tex.outputs['Color'], em.inputs['Color'])
    else:
        em.inputs['Color'].default_value = (*rgb, 1.0)
    m.use_backface_culling = False
    return m


guard()
acquire(directory=pool)
try:
    out.mkdir(parents=True)
    report = {'groups': {}}
    for gid, (obj_name, origin) in GROUPS.items():
        guard()
        blend = cand / f'group-{gid}.blend'
        pin = sha(blend)
        bpy.ops.wm.open_mainfile(filepath=str(blend))
        src = bpy.data.objects[obj_name]
        assert all(abs(a - b) < 1e-9 for ra, rb in zip(src.matrix_world, Matrix.Identity(4)) for a, b in zip(ra, rb)), 'candidate matrix'
        exact = bpy.data.materials['Private exact-source stone atlas']
        image = next(n for n in exact.node_tree.nodes if n.type == 'TEX_IMAGE').image
        assert image.packed_file is not None
        m_exact = unlit('bank exact source stone atlas', image=image)
        m_unk = unlit('bank unclassified inferred surface (appearance pending)', rgb=UNKNOWN_RGB)
        # the user-approved GLB's own triangles are the source (identical triangulation of any
        # non-planar n-gon); the editable master supplies only the packed exact atlas image
        import numpy as np
        approved_glb = cand / f'group-{gid}.glb'
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(approved_glb))
        imported = [o for o in bpy.data.objects if o not in before and o.type == 'MESH']
        assert len(imported) == 1, imported
        imp = imported[0]
        mesh = imp.data.copy()
        mesh.transform(imp.matrix_world)
        mesh.transform(Matrix.Translation([-c for c in origin]))
        names = [s.material.name if s.material else None for s in imp.material_slots]
        mi = np.zeros(len(mesh.polygons), np.int32)
        imp.data.polygons.foreach_get('material_index', mi)
        mesh.materials.clear()
        for nm in names:
            mesh.materials.append(m_exact if nm and nm.startswith('Private exact-source stone atlas') else m_unk)
        mesh.polygons.foreach_set('material_index', mi)
        chk = np.zeros(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get('material_index', chk)
        assert np.array_equal(chk, mi)
        assert all(len(p.vertices) == 3 for p in mesh.polygons)
        scene = bpy.data.scenes.new('default')
        root = bpy.data.objects.new('EXPORT map', None)
        group = bpy.data.objects.new('EXPORT group', None)
        part = bpy.data.objects.new('EXPORT part', mesh)
        for ob, nm in ((root, 'map'), (group, f'group-{gid}'), (part, f'building-{gid}')):
            scene.collection.objects.link(ob)
            ob['editor_node_name'] = nm
        group.parent = root
        part.parent = group
        root.rotation_euler.x = -math.pi / 2
        # node extras exactly as the installed rows carry them: the editor's projection library resolves
        # the asset from the group node's asset_group (a GLB without it breaks map startup)
        group['asset_group'] = f'croisement03-group-{gid}'
        part['source_obstacle'] = int(gid)
        bpy.context.window.scene = scene
        bpy.context.view_layer.update()
        dst = out / f'croisement03-group-{gid}'
        dst.mkdir()
        glb = dst / 'model.glb'
        bpy.ops.export_scene.gltf(filepath=str(glb), export_format='GLB', use_active_scene=True, export_yup=False,
                                  export_extras=True, export_animations=False, export_cameras=False, export_lights=False,
                                  export_image_format='AUTO')
        data = glb.read_bytes()
        n, kind = struct.unpack_from('<II', data, 12)
        doc = json.loads(data[20:20 + n])
        for item in doc['nodes']:
            ex = item.get('extras', {})
            if 'editor_node_name' in ex:
                item['name'] = ex.pop('editor_node_name')
            if not ex:
                item.pop('extras', None)
        doc['scenes'][0]['name'] = 'default'
        chunk = json.dumps(doc, separators=(',', ':')).encode()
        chunk += b' ' * (-len(chunk) % 4)
        binary = data[20 + n:]
        glb.write_bytes(struct.pack('<4sII', b'glTF', 2, 20 + len(chunk) + len(binary)) + struct.pack('<II', len(chunk), kind) + chunk + binary)
        assert sha(blend) == pin
        report['groups'][gid] = {'candidate_blend': str(blend), 'candidate_blend_sha256': pin,
                                 'approved_glb': str(approved_glb), 'approved_glb_sha256': sha(approved_glb), 'origin': origin,
                                 'model': str(glb), 'model_sha256': sha(glb), 'faces': len(mesh.polygons),
                                 'materials': [m.name for m in mesh.materials],
                                 'faces_per_material': np.bincount(mi, minlength=len(names)).tolist()}
    (out / 'export-report.json').write_text(json.dumps(report, indent=1) + '\n')
finally:
    release()

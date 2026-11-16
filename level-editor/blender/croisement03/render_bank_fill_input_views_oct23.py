"""Render fill-input views of the USER-APPROVED bank geometry 052/053/054 (no model writes).

Arguments after ``--``: group-052.blend group-053.blend group-054.blend out_dir pool

Opens the approved editable master of 052 and appends the approved 053/054 objects in memory (never
saved; hash guard before/after). Targets: each group alone and ``bank`` (the three together), each
framed to its objects along the saved 'Bank view0..7' directions (view0 = original game camera).
Per target and view, pixel-centre sampling (filter 0.01), transparent film:
  textured-i.png  saved materials (exact atlas texels; unknown surfaces in their neutral review gray)
  solid-i.png     every material replaced by one gray diffuse under the saved sun
  editable-i.png  semantic emission: white = unknown surface (material 'Unclassified inferred bank
                  surface'); black = protected: every face of the exact-source atlas material,
                  except, when a semantic atlas is given (6th argument), its white texels (alpha-0
                  exact-atlas texels whose source pixel is not one of the 923 pending pixels)
Also writes stats.json: per object world/game area of unknown vs exact faces and the coverage of the
'Inferred surface unwrap' UV layer that will receive the fill.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy, bmesh
from mathutils import Vector, Matrix

args = sys.argv[sys.argv.index('--') + 1:]
masters = [Path(a) for a in args[:3]]
out, pool = Path(args[3]), Path(args[4])
sem_atlas = Path(args[5]) if len(args) > 5 else None  # white = fillable exact-atlas texel
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
pins = {str(p): sha(p) for p in masters + ([sem_atlas] if sem_atlas else [])}
NAMES = {'group-052': 'Candidate bank 52', 'group-053': 'Candidate bank 53', 'group-054': 'Candidate bank 54'}
UNKNOWN, EXACT = 'Unclassified inferred bank surface', 'Private exact-source stone atlas'
S, C = 0.5735764363510461, 0.8191520442889918  # sin/cos 35 deg (game axis scale x, y*S, z*C)


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3 + 2 * 1024 ** 3, 'RAM reserve (10 GiB + ~2 GiB job)'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert {str(p): sha(p) for p in masters + ([sem_atlas] if sem_atlas else [])} == pins


def semantic_materials():
    table = {}
    for mat in list(bpy.data.materials):
        if not mat.use_nodes:
            continue
        clone = bpy.data.materials.new('Semantic ' + mat.name)
        clone.use_nodes = True
        nt = clone.node_tree
        nt.nodes.clear()
        outn = nt.nodes.new('ShaderNodeOutputMaterial')
        em = nt.nodes.new('ShaderNodeEmission')
        nt.links.new(em.outputs[0], outn.inputs['Surface'])
        if mat.name.startswith(UNKNOWN):
            em.inputs['Color'].default_value = (1, 1, 1, 1)
        elif mat.name.startswith(EXACT) and sem_atlas:
            src = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE')
            tex = nt.nodes.new('ShaderNodeTexImage')
            tex.image = bpy.data.images.load(str(sem_atlas.resolve()), check_existing=True)
            tex.image.colorspace_settings.name = 'Non-Color'
            tex.interpolation = 'Closest'
            assert not src.inputs['Vector'].is_linked  # the atlas samples the active render UV, as here
            nt.links.new(tex.outputs['Color'], em.inputs['Color'])
        else:
            em.inputs['Color'].default_value = (0, 0, 0, 1)
        table[mat.name] = clone
    return table


def solid_materials():
    table = {}
    for mat in list(bpy.data.materials):
        clone = bpy.data.materials.new('Solid ' + mat.name)
        clone.use_nodes = True
        nt = clone.node_tree
        nt.nodes.clear()
        outn = nt.nodes.new('ShaderNodeOutputMaterial')
        bsdf = nt.nodes.new('ShaderNodeBsdfDiffuse')
        bsdf.inputs['Color'].default_value = (0.5, 0.5, 0.5, 1)
        nt.links.new(bsdf.outputs[0], outn.inputs['Surface'])
        table[mat.name] = clone
    return table


def area_stats(o):
    me = o.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.transform(o.matrix_world)
    uv_inf = bm.loops.layers.uv['Inferred surface unwrap']
    acc = {}
    uv_area = 0.0
    for f in bm.faces:
        name = me.materials[f.material_index].name
        cls = 'unknown' if name.startswith(UNKNOWN) else ('exact' if name.startswith(EXACT) else name)
        # game-unit area: scale axes (x, y*S, z*C) on the fan triangles
        pts = [Vector((v.co.x, v.co.y * S, v.co.z * C)) for v in f.verts]
        a = sum(((pts[k] - pts[0]).cross(pts[k + 1] - pts[0])).length / 2 for k in range(1, len(pts) - 1))
        acc[cls] = acc.get(cls, 0.0) + a
        if cls == 'unknown':
            uvs = [l[uv_inf].uv for l in f.loops]
            uv_area += abs(sum((uvs[k] - uvs[0]).cross(uvs[k + 1] - uvs[0]) / 2 for k in range(1, len(uvs) - 1)))
    nf = {}
    for f in bm.faces:
        name = me.materials[f.material_index].name
        nf[name] = nf.get(name, 0) + 1
    bm.free()
    tot = sum(acc.values())
    return {'game_area': acc, 'unknown_share': acc.get('unknown', 0.0) / tot if tot else None, 'faces_by_material': nf,
            'inferred_unwrap_uv_area_of_unknown_faces': uv_area}


guard()
acquire(directory=pool)
try:
    guard()
    bpy.ops.wm.open_mainfile(filepath=str(masters[0].resolve()))
    s = bpy.context.scene
    for m in masters[1:]:
        with bpy.data.libraries.load(str(m.resolve()), link=False) as (src, dst):
            dst.objects = [n for n in src.objects if n in NAMES.values()]
        for o in dst.objects:
            s.collection.objects.link(o)
    assert all(n in s.objects for n in NAMES.values()), [o.name for o in s.objects]
    s.render.engine = 'CYCLES'
    s.cycles.seed = 17
    s.cycles.use_denoising = False
    s.cycles.filter_width = 0.01
    s.render.threads_mode = 'FIXED'
    s.render.threads = 2
    s.render.film_transparent = True
    s.render.image_settings.file_format = 'PNG'
    s.render.image_settings.color_mode = 'RGBA'
    s.render.image_settings.color_depth = '8'
    s.view_settings.view_transform = 'Standard'
    s.view_settings.look = 'None'
    meshes = [s.objects[n] for n in NAMES.values()]
    for o in s.objects:
        if o.type == 'MESH' and o not in meshes:
            o.hide_render = True
    stats = {g: area_stats(s.objects[n]) for g, n in NAMES.items()}
    slots = [(o, i, sl.material) for o in meshes for i, sl in enumerate(o.material_slots)]
    semantic = semantic_materials()
    solid = solid_materials()
    bookmarks = [s.objects[f'Bank view{i}'] for i in range(8)]
    cam_data = bpy.data.cameras.new('Bank fill-input camera')
    cam_data.type = 'ORTHO'
    cam_data.clip_start = 1
    cam_data.clip_end = 20000
    cam = bpy.data.objects.new('Bank fill-input camera', cam_data)
    s.collection.objects.link(cam)
    s.camera = cam
    out.mkdir()
    records = []
    targets = [('bank', list(NAMES.values()), 512)] + [(g, [n], 384) for g, n in NAMES.items()]
    for target, names, res in targets:
        for o in meshes:
            o.hide_render = o.name not in names
        s.render.resolution_x = s.render.resolution_y = res
        s.render.resolution_percentage = 100
        folder = out / target
        folder.mkdir()
        for i, book in enumerate(bookmarks):
            rot = book.matrix_world.to_3x3()
            inv = rot.transposed()
            pts = [o.matrix_world @ Vector(c) for o in meshes if o.name in names for c in o.bound_box]
            local = [inv @ p for p in pts]
            xs, ys = [p.x for p in local], [p.y for p in local]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            centre = rot @ Vector((cx, cy, 0)) + rot @ Vector((0, 0, max(p.z for p in local) + 3000))
            cam.matrix_world = Matrix.Translation(centre) @ rot.to_4x4()
            cam_data.ortho_scale = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.12
            bpy.context.view_layer.update()
            for mode in ('textured', 'solid', 'editable'):
                for o, k, mat in slots:
                    o.material_slots[k].material = mat if mode == 'textured' else (solid if mode == 'solid' else semantic).get(mat.name, mat)
                s.cycles.samples = 4 if mode == 'editable' else 16
                path = folder / f'{mode}-{i}.png'
                s.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                records.append({'target': target, 'view': i, 'mode': mode, 'file': str(path), 'camera': 'Bank fill-input camera',
                                'bookmark': book.name, 'camera_matrix_world': [list(r) for r in cam.matrix_world],
                                'ortho_scale': cam_data.ortho_scale, 'resolution': [res, res], 'objects': names})
            for o, k, mat in slots:
                o.material_slots[k].material = mat
        guard()
    (out / 'renders.json').write_text(json.dumps({'status': 'APPROVED_GEOMETRY_VIEWS_REQUIRE_VISUAL_REVIEW', 'model_sha256': pins,
                                                  'filter_width': 0.01, 'samples': {'textured': 16, 'solid': 16, 'editable': 4},
                                                  'view0': 'Bank view0 direction = original game camera (35 degree oblique orthographic)',
                                                  'records': records, 'area_stats': stats,
                                                  'limits': ['Approved 052/053/054 only; neighbours (094-097, rocks, Tree01) not rendered.',
                                                             'Semantic editable pass uses material identity only (whole exact material protected), never gray colour.']},
                                                 indent=2) + '\n')
    guard()
finally:
    release()

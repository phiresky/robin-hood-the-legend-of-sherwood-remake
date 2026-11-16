"""Render saved bank worker views for review and fill-input preparation (no model writes).

Arguments after ``--``: worker.blend out_dir pool

Targets: ``whole`` (all seven bank meshes, saved "Bank view0..7" bookmarks, view0 = original
game camera) and one target per bank group (object isolated, same eight directions, framed to the
object). Per target and view it renders, with pixel-centre sampling (filter 0.01):
  textured-i.png  saved materials, transparent film (alpha = object coverage)
  solid-i.png     every material replaced by one gray diffuse under the saved world/sun
  editable-i.png  semantic emission: white = unknown bank surface (unclassified material, or
                  atlas texel with zero alpha); black = protected (source texels, retained context)
The saved file is never written; a hash guard checks it before and after.
"""
import sys, json, math, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Vector, Matrix

worker, out, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
pin = sha(worker)
GROUPS = {'group-052': ['Candidate bank 52'], 'group-053': ['Candidate bank 53'], 'group-054': ['Candidate bank 54'],
          'group-094': ['building-094.001'], 'group-095': ['building-095.001'], 'group-096': ['building-096.001'],
          'group-097': ['building-097.001']}


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert sha(worker) == pin


def semantic_materials():
    """Emission-only copies: white where the surface is unknown, black where protected."""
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
        if mat.name == 'Unclassified inferred bank surface':
            em.inputs['Color'].default_value = (1, 1, 1, 1)
        elif mat.name == 'Private exact-source stone atlas':
            src = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE')
            tex = nt.nodes.new('ShaderNodeTexImage')
            tex.image = src.image
            tex.interpolation = 'Closest'
            inv = nt.nodes.new('ShaderNodeMath')
            inv.operation = 'SUBTRACT'
            inv.inputs[0].default_value = 1.0
            nt.links.new(tex.outputs['Alpha'], inv.inputs[1])
            nt.links.new(inv.outputs[0], em.inputs['Strength'])
            em.inputs['Color'].default_value = (1, 1, 1, 1)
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


guard()
acquire(directory=pool)
try:
    guard()
    bpy.ops.wm.open_mainfile(filepath=str(worker.resolve()))
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    s.cycles.samples = 16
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
    for marker in s.timeline_markers:
        marker.camera = None
    meshes = [o for o in s.objects if o.type == 'MESH']
    slots = [(o, i, sl.material) for o in meshes for i, sl in enumerate(o.material_slots)]
    semantic = semantic_materials()
    solid = solid_materials()
    bookmarks = [s.objects[f'Bank view{i}'] for i in range(8)]
    cam_data = bpy.data.cameras.new('Bank completion group camera')
    cam_data.type = 'ORTHO'
    cam_data.clip_start = 1
    cam_data.clip_end = 20000
    group_cam = bpy.data.objects.new('Bank completion group camera', cam_data)
    s.collection.objects.link(group_cam)
    out.mkdir()
    records = []
    targets = [('whole', [o.name for o in meshes], 512)] + [(g, names, 384) for g, names in GROUPS.items()]
    for target, names, res in targets:
        for o in meshes:
            o.hide_render = o.name not in names
        s.render.resolution_x = s.render.resolution_y = res
        s.render.resolution_percentage = 100
        folder = out / target
        folder.mkdir()
        for i, book in enumerate(bookmarks):
            if target == 'whole':
                cam = book
            else:
                rot = book.matrix_world.to_3x3()
                inv = rot.transposed()
                pts = [o.matrix_world @ Vector(c) for o in meshes if o.name in names for c in o.bound_box]
                local = [inv @ p for p in pts]
                xs = [p.x for p in local]
                ys = [p.y for p in local]
                cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
                centre = rot @ Vector((cx, cy, 0)) + rot @ Vector((0, 0, max(p.z for p in local) + 3000))
                group_cam.matrix_world = Matrix.Translation(centre) @ rot.to_4x4()
                cam_data.ortho_scale = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.12
                cam = group_cam
            s.camera = cam
            bpy.context.view_layer.update()
            for mode in ('textured', 'solid', 'editable'):
                if mode == 'editable' and target != 'whole':
                    continue
                for o, k, mat in slots:
                    o.material_slots[k].material = mat if mode == 'textured' else (solid if mode == 'solid' else semantic).get(mat.name, mat)
                s.cycles.samples = 4 if mode == 'editable' else 16
                path = folder / f'{mode}-{i}.png'
                s.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                records.append({'target': target, 'view': i, 'mode': mode, 'file': str(path), 'camera': cam.name,
                                'camera_matrix_world': [list(r) for r in cam.matrix_world], 'ortho_scale': cam.data.ortho_scale,
                                'resolution': [res, res], 'objects': names})
            for o, k, mat in slots:
                o.material_slots[k].material = mat
        guard()
    (out / 'renders.json').write_text(json.dumps({'status': 'SAVED_WORKER_VIEWS_REQUIRE_VISUAL_REVIEW', 'model_sha256': pin,
                                                  'filter_width': 0.01, 'samples': {'textured': 16, 'solid': 16, 'editable': 4},
                                                  'view0': 'Saved Bank view0 bookmark = original game camera direction (35 degree oblique)',
                                                  'records': records,
                                                  'limits': ['Isolated bank; Tree18/Tree01 and other neighbours not rendered.',
                                                             'Semantic editable pass uses material identity and atlas alpha, never gray colour.']}, indent=2) + '\n')
    guard()
finally:
    release()

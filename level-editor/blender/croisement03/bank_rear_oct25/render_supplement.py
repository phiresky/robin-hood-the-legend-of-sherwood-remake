"""Render fill-input views of single bank / context-mass objects (no model writes).

Arguments after ``--``: spec.json out_dir pool

spec.json: {"targets": [{"name", "blend", "blend_sha256", "object", "semantic": {"<image name>": "<png>" | ...},
             "default": "white" | "black"}]}
Per target the blend is opened (never saved; hash guard before/after), only `object` renders, framed along
the saved 'Bank view0..7' directions (view0 = original game camera), 384 px, pixel-centre sampling,
transparent film:
  textured-i.png  saved materials
  solid-i.png     every material one gray diffuse under the saved sun
  editable-i.png  semantic emission: a material whose image texture is listed in `semantic` samples that
                  semantic PNG (white = editable texel, black = protected) through the material's own UV
                  wiring, Closest; any other material is `default` (white for the context masses whose whole
                  surface is unknown, black for the bank groups). Every material on the object must be
                  classified (unlisted images under default 'black' are protected).
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Vector, Matrix

args = sys.argv[sys.argv.index('--') + 1:]
spec_path, out, pool = Path(args[0]), Path(args[1]), Path(args[2])
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
spec = json.loads(spec_path.read_text())
pins = {t['blend']: t['blend_sha256'] for t in spec['targets']}
for t in spec['targets']:
    for png in t.get('semantic', {}).values():
        pins[png] = sha(png)


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3 + 2 * 1024 ** 3, 'RAM reserve (10 GiB + ~2 GiB job)'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert {p: sha(p) for p in pins} == pins, 'input drift'


def material_images(mat):
    return [n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image is not None] if mat.use_nodes else []


def semantic_material(mat, semantic, default):
    clone = mat.copy() if mat.use_nodes else bpy.data.materials.new('Semantic ' + mat.name)
    clone.name = 'Semantic ' + mat.name
    clone.use_nodes = True
    nt = clone.node_tree
    texs = material_images(clone)
    hit = [n for n in texs if n.image.name in semantic]
    for n in list(nt.nodes):
        if n.type in ('OUTPUT_MATERIAL',):
            nt.nodes.remove(n)
    outn = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    nt.links.new(em.outputs[0], outn.inputs['Surface'])
    if hit:
        assert len(hit) == 1, mat.name
        tex = hit[0]
        png = semantic[tex.image.name]
        tex.image = bpy.data.images.load(str(Path(png).resolve()), check_existing=True)
        tex.image.colorspace_settings.name = 'Non-Color'
        tex.interpolation = 'Closest'
        nt.links.new(tex.outputs['Color'], em.inputs['Color'])
        cls = 'semantic:' + png
    else:
        v = 1.0 if default == 'white' else 0.0
        em.inputs['Color'].default_value = (v, v, v, 1)
        cls = default
    return clone, cls


def solid_material(mat):
    clone = bpy.data.materials.new('Solid ' + mat.name)
    clone.use_nodes = True
    nt = clone.node_tree
    nt.nodes.clear()
    outn = nt.nodes.new('ShaderNodeOutputMaterial')
    bsdf = nt.nodes.new('ShaderNodeBsdfDiffuse')
    bsdf.inputs['Color'].default_value = (0.5, 0.5, 0.5, 1)
    nt.links.new(bsdf.outputs[0], outn.inputs['Surface'])
    return clone


guard()
acquire(directory=pool)
try:
    guard()
    out.mkdir()
    records, classes = [], {}
    for t in spec['targets']:
        bpy.ops.wm.open_mainfile(filepath=str(Path(t['blend']).resolve()))
        s = bpy.context.scene
        obj = s.objects[t['object']]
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
        s.render.resolution_x = s.render.resolution_y = 384
        s.render.resolution_percentage = 100
        for o in s.objects:
            if o.type == 'MESH':
                o.hide_render = o != obj
        slots = [(k, sl.material) for k, sl in enumerate(obj.material_slots)]
        sem, solid, cls = {}, {}, {}
        for k, mat in slots:
            sem[k], cls[mat.name] = semantic_material(mat, t.get('semantic', {}), t['default'])
            solid[k] = solid_material(mat)
        classes[t['name']] = cls
        used = {c.split(':', 1)[1] for c in cls.values() if c.startswith('semantic:')}
        assert used == set(t.get('semantic', {}).values()), (t['name'], cls, [n.image.name for m in bpy.data.materials if m.use_nodes for n in material_images(m)])
        bookmarks = [s.objects[f'Bank view{i}'] for i in range(8)]
        if t.get('directions'):
            bookmarks=[]
            for i,d in enumerate(t['directions']):
                book=bpy.data.objects.new(f'Lower rear {i}',None)
                book.matrix_world=Vector(d).to_track_quat('Z','Y').to_matrix().to_4x4()
                bookmarks.append(book)
        cam_data = bpy.data.cameras.new('Fill-input camera')
        cam_data.type = 'ORTHO'
        cam_data.clip_start = 1
        cam_data.clip_end = 20000
        cam = bpy.data.objects.new('Fill-input camera', cam_data)
        s.collection.objects.link(cam)
        s.camera = cam
        folder = out / t['name']
        folder.mkdir()
        for i, book in enumerate(bookmarks):
            rot = book.matrix_world.to_3x3()
            inv = rot.transposed()
            local = [inv @ (obj.matrix_world @ Vector(c)) for c in obj.bound_box]
            xs, ys = [p.x for p in local], [p.y for p in local]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            centre = rot @ Vector((cx, cy, 0)) + rot @ Vector((0, 0, max(p.z for p in local) + 3000))
            cam.matrix_world = Matrix.Translation(centre) @ rot.to_4x4()
            cam_data.ortho_scale = max(max(xs) - min(xs), max(ys) - min(ys)) * 1.12
            bpy.context.view_layer.update()
            for mode in ('textured', 'solid', 'editable'):
                for k, mat in slots:
                    obj.material_slots[k].material = mat if mode == 'textured' else (solid if mode == 'solid' else sem)[k]
                s.cycles.samples = 4 if mode == 'editable' else 16
                path = folder / f'{mode}-{i}.png'
                s.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                records.append({'target': t['name'], 'view': i, 'mode': mode, 'file': str(path), 'bookmark': book.name,
                                'camera_matrix_world': [list(r) for r in cam.matrix_world], 'ortho_scale': cam_data.ortho_scale,
                                'resolution': [384, 384], 'object': t['object']})
            for k, mat in slots:
                obj.material_slots[k].material = mat
        guard()
    (out / 'renders.json').write_text(json.dumps({'status': 'VIEWS_REQUIRE_VISUAL_REVIEW', 'pins': pins, 'spec': spec, 'spec_sha256': sha(spec_path),
                                                  'material_classes': classes, 'filter_width': 0.01,
                                                  'samples': {'textured': 16, 'solid': 16, 'editable': 4},
                                                  'view0': 'Bank view0 direction = original game camera (35 degree oblique orthographic)',
                                                  'records': records}, indent=2) + '\n')
    guard()
finally:
    release()

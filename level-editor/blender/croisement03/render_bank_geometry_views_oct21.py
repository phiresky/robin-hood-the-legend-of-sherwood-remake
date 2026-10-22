"""Render frozen review cameras for one bank model (approved worker or candidate); no model writes.

Arguments after ``--``: model.blend frames.json out_dir pool

frames.json: {"frames": [{"key", "objects": [...], "mode": "solid"|"textured", "matrix_world", "ortho_scale",
"resolution": [w, h]}]}. Solid = every material replaced by one gray diffuse under the saved
review sun/world (same convention as the earlier bank sheets); textured = saved materials.
Film is transparent; sheets composite onto navy later. Pixel-centre sampling (filter 0.01).
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Matrix

model, frames_path, out, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
pin = sha(model)
frames = json.loads(frames_path.read_text())['frames']


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert sha(model) == pin


guard()
acquire(directory=pool)
try:
    guard()
    bpy.ops.wm.open_mainfile(filepath=str(model.resolve()))
    s = bpy.context.scene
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
    meshes = [o for o in s.objects if o.type == 'MESH']
    slots = [(o, i, sl.material) for o in meshes for i, sl in enumerate(o.material_slots)]
    gray = bpy.data.materials.new('Review solid gray')
    gray.use_nodes = True
    nt = gray.node_tree
    nt.nodes.clear()
    o_n = nt.nodes.new('ShaderNodeOutputMaterial')
    d_n = nt.nodes.new('ShaderNodeBsdfDiffuse')
    d_n.inputs['Color'].default_value = (0.5, 0.5, 0.5, 1)
    nt.links.new(d_n.outputs[0], o_n.inputs['Surface'])
    cam_data = bpy.data.cameras.new('Geometry revision review camera')
    cam_data.type = 'ORTHO'
    cam_data.clip_start = 1
    cam_data.clip_end = 20000
    cam = bpy.data.objects.new('Geometry revision review camera', cam_data)
    s.collection.objects.link(cam)
    s.camera = cam
    out.mkdir()
    records = []
    for fr in frames:
        for o in meshes:
            o.hide_render = o.name not in fr['objects']
        for o, k, mat in slots:
            o.material_slots[k].material = gray if fr['mode'] == 'solid' else mat
        cam.matrix_world = Matrix(fr['matrix_world'])
        cam_data.ortho_scale = fr['ortho_scale']
        s.render.resolution_x, s.render.resolution_y = fr['resolution']
        s.render.resolution_percentage = 100
        s.cycles.samples = 16 if fr['mode'] == 'solid' else 4
        path = out / f"{fr['key']}.png"
        s.render.filepath = str(path)
        bpy.context.view_layer.update()
        bpy.ops.render.render(write_still=True)
        records.append({**fr, 'file': path.name})
    for o, k, mat in slots:
        o.material_slots[k].material = mat
    (out / 'renders.json').write_text(json.dumps({'model': str(model), 'model_sha256': pin, 'records': records}, indent=1) + '\n')
    guard()
finally:
    release()

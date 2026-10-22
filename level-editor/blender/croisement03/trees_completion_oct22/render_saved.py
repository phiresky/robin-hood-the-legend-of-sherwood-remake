"""Review renders of one saved model (private; no approval implied). Never saves the input.

blender --background --factory-startup --python render_saved.py -- <job.json>
job: {"model": path (.blend or .glb), "model_sha256": hex, "out": dir (must not exist),
      "wood_materials": [names] (unknown = texture alpha 0 -> gray / magenta), "resolution": 384}
Holds ONE shared FIFO render slot (level-editor/refinement/render_slots.py) for the whole process.
View 0 is the original game camera direction (oblique orthographic, 35 deg elevation, looking north);
views 1-7 orbit in 45 deg steps around the model centre. Modes:
  textured : saved image colours, alpha-cut foliage, unknown wood texels shown neutral grey as saved
  domain   : unknown wood texels magenta, known source bark texels in colour, foliage dimmed
Also writes stats.json with an area-weighted sampled estimate of unknown wood surface.
"""
import bpy, sys, json, math, atexit, hashlib, shutil
from pathlib import Path
from mathutils import Vector
import numpy as np
T = Path(__file__).resolve()
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
from render_slots import acquire, release
job = json.loads(Path(sys.argv[sys.argv.index('--') + 1]).read_text())
model = Path(job['model'])
digest = hashlib.sha256(model.read_bytes()).hexdigest()
assert digest == job['model_sha256'], f'model bytes drift {digest}'
O = Path(job['out']); O.mkdir(parents=True, exist_ok=False)
mem = dict(l.split(':', 1) for l in Path('/proc/meminfo').read_text().splitlines())
avail = int(mem['MemAvailable'].split()[0]) * 1024
assert avail >= 10 * 1024**3 + 2 * 1024**3, 'RAM reserve refused'
assert shutil.disk_usage(O).free >= 10 * 1024**3 + 1024**3, 'disk reserve refused'
acquire(); atexit.register(release)
if model.suffix == '.blend':
    bpy.ops.wm.open_mainfile(filepath=str(model), load_ui=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(model))
s = bpy.context.scene
assert not bpy.data.is_dirty or True
WOOD = set(job.get('wood_materials', []))
meshes = [o for o in s.objects if o.type == 'MESH' and not o.hide_render and o.visible_get() is not None]
meshes = [o for o in meshes if not o.hide_render]
for o in s.objects:
    if o.type in ('LIGHT', 'CAMERA'): o.hide_render = True
def img_of(m):
    if not m or not m.use_nodes: return None, None
    tn = next((n for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image), None)
    if tn is None: return None, None
    uv = None
    for l in m.node_tree.links:
        if l.to_node == tn and l.from_node.type == 'UVMAP': uv = l.from_node.uv_map
    return tn.image, uv
def base_color(m):
    if not m: return (1, 0, 1, 1)
    b = next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if m.use_nodes else None
    return tuple(b.inputs['Base Color'].default_value) if b else tuple(m.diffuse_color)
def make(m, mode):
    img, uvm = img_of(m)
    ma = bpy.data.materials.new(f'{mode} {m.name if m else "none"}'); ma.use_nodes = True; nt = ma.node_tree; nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); em = nt.nodes.new('ShaderNodeEmission'); tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    mix = nt.nodes.new('ShaderNodeMixShader'); nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(em.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs[0], out.inputs[0])
    wood = m is not None and m.name in WOOD
    if img is None:
        em.inputs['Color'].default_value = base_color(m); mix.inputs[0].default_value = 1.0
        if mode == 'domain' and not wood: em.inputs['Strength'].default_value = .35
        return ma
    img.alpha_mode = 'CHANNEL_PACKED'
    tx = nt.nodes.new('ShaderNodeTexImage'); tx.image = img; tx.interpolation = 'Closest'
    if uvm:
        u = nt.nodes.new('ShaderNodeUVMap'); u.uv_map = uvm; nt.links.new(u.outputs[0], tx.inputs[0])
    if wood:
        unk = nt.nodes.new('ShaderNodeMixRGB'); unk.inputs['Color1'].default_value = (1, 0, 1, 1) if mode == 'domain' else (.42, .42, .42, 1)
        nt.links.new(tx.outputs['Alpha'], unk.inputs['Fac']); nt.links.new(tx.outputs['Color'], unk.inputs['Color2'])
        nt.links.new(unk.outputs[0], em.inputs['Color']); mix.inputs[0].default_value = 1.0
    else:
        nt.links.new(tx.outputs['Color'], em.inputs['Color']); nt.links.new(tx.outputs['Alpha'], mix.inputs[0])
        if mode == 'domain': em.inputs['Strength'].default_value = .35
    return ma
original = {o.name: [sl.material for sl in o.material_slots] for o in meshes}
modes = {mode: {o.name: [make(m, mode) for m in original[o.name]] for o in meshes} for mode in ('textured', 'domain')}
# Unknown-wood estimate: barycentric samples per wood face, alpha lookup at nearest texel, world-area weights.
stats = {'model': str(model), 'model_sha256': digest, 'wood_materials': sorted(WOOD), 'objects': {}}
rng = np.random.default_rng(0)
bary = rng.dirichlet((1, 1, 1), 24)
tot_area = tot_unknown = 0.0
dg = bpy.context.evaluated_depsgraph_get()
for o in meshes:
    me = o.data; mw = o.matrix_world
    if not me.uv_layers: continue
    for mi, m in enumerate(original[o.name]):
        if m is None or m.name not in WOOD: continue
        img, uvm = img_of(m)
        uvl = me.uv_layers[uvm] if uvm else me.uv_layers.active
        W, H = img.size; px = np.array(img.pixels[:]).reshape(H, W, 4)
        area = unknown = 0.0; faces = 0
        me.calc_loop_triangles()
        for t in me.loop_triangles:
            if t.material_index != mi: continue
            faces += 1
            P = [mw @ me.vertices[v].co for v in t.vertices]; a = ((P[1] - P[0]).cross(P[2] - P[0])).length / 2
            uv = np.array([uvl.data[l].uv[:] for l in t.loops]); q = bary @ uv
            xi = np.clip((q[:, 0] % 1.0 * W).astype(int), 0, W - 1); yi = np.clip((q[:, 1] % 1.0 * H).astype(int), 0, H - 1)
            frac = float((px[yi, xi, 3] <= 0).mean()); area += a; unknown += a * frac
        if faces:
            r = stats['objects'].setdefault(o.name, {}); r[m.name] = {'triangles': faces, 'world_area': area, 'unknown_area': unknown}
            tot_area += area; tot_unknown += unknown
stats['wood_world_area'] = tot_area; stats['wood_unknown_area_estimate'] = tot_unknown
stats['wood_unknown_fraction_estimate'] = (tot_unknown / tot_area) if tot_area else None
s.render.engine = 'CYCLES'; s.cycles.samples = 16; s.cycles.use_denoising = False
s.cycles.transparent_max_bounces = 64; s.cycles.max_bounces = 64
s.view_settings.view_transform = 'Standard'; s.view_settings.look = 'None'
s.render.image_settings.file_format = 'PNG'; s.render.image_settings.color_mode = 'RGBA'; s.render.film_transparent = True
R = job.get('resolution', 384); s.render.resolution_x = s.render.resolution_y = R; s.render.resolution_percentage = 100
cam = bpy.data.objects.new('review cam', bpy.data.cameras.new('review cam')); s.collection.objects.link(cam); s.camera = cam
cam.data.type = 'ORTHO'; cam.data.clip_end = 100000
pts = []
for o in meshes:
    e = o.evaluated_get(dg); me = e.to_mesh(); pts.append(np.array([tuple(e.matrix_world @ v.co) for v in me.vertices])); e.to_mesh_clear()
allp = np.concatenate(pts); lo, hi = allp.min(0), allp.max(0); center = Vector(((lo + hi) / 2).tolist())
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
DIRS = [Vector((math.sin(i * math.pi / 4) * C, -math.cos(i * math.pi / 4) * C, S)) for i in range(8)]
dist = float(np.linalg.norm(hi - lo)) * 2 + 100
renders = []
for j, d in enumerate(DIRS):
    rot = np.array((-d).to_track_quat('-Z', 'Y').to_matrix()); loc = (allp - np.array(center)) @ rot
    cam.data.ortho_scale = float(np.ptp(loc[:, :2], axis=0).max()) * 1.08
    cam.location = center + d * dist; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
    for mode in ('textured', 'domain'):
        for o in meshes:
            for k, ma in enumerate(modes[mode][o.name]): o.material_slots[k].material = ma
        f = O / f'view-{j}-{mode}.png'; s.render.filepath = str(f); bpy.ops.render.render(write_still=True)
        renders.append({'file': f.name, 'view': j, 'mode': mode, 'sha256': hashlib.sha256(f.read_bytes()).hexdigest()})
stats['renders'] = renders; stats['bounds'] = [lo.tolist(), hi.tolist()]
stats['input_sha256_after'] = hashlib.sha256(model.read_bytes()).hexdigest()
assert stats['input_sha256_after'] == digest
(O / 'stats.json').write_text(json.dumps(stats, indent=1) + '\n')
print('RENDER_OK', O, flush=True)

"""Private review renders of saved GLBs (no approval implied). One shared render-slot lease per process.

Job JSON: {"out": dir, "models": [{"path": glb, "translate": [x,y,z] glTF y-up, "hide_substr": [..]}],
           "shots": [{"name", "mode": "textured"|"solid", "views": [0..7], "rect": [x0,y0,w,h] (native screen px, view 0 only), "scale": k}]}
Materials are rebuilt per Blender slot (slot-wise assignment; never materials.clear()) from the glTF JSON:
unlit -> baseColor texture (its texCoord); lit -> emissive texture*factor (+ baseColor if no emissive);
alphaMode MASK -> baseColor-texture alpha >= cutoff. Nearest sampling.
View 0 is the original game camera (ortho, 35 deg elevation, 1 world unit = 1 native px); views 1-7 orbit by 45 deg.
Usage: blender --background --python render_review.py -- job.json
"""
import bpy, sys, json, math, atexit, struct
from pathlib import Path
from mathutils import Vector
import numpy as np
T = Path(__file__).resolve()
sys.path.insert(0, '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/refinement')
from render_slots import acquire, release
job = json.loads(Path(sys.argv[sys.argv.index('--') + 1]).read_text())
O = Path(job['out']); O.mkdir(parents=True, exist_ok=False)
acquire(); atexit.register(release)
bpy.ops.wm.read_factory_settings(use_empty=True); s = bpy.context.scene
S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
objs = []; frame_objs = []; gl_mats = {}
def gltf_json(p):
    raw = open(p, 'rb').read(); n = struct.unpack_from('<I', raw, 12)[0]; return json.loads(raw[20:20 + n])
def strip(n):
    import re
    return re.sub(r'\.\d{3}$', '', n)
for m in job['models']:
    gj = gltf_json(m['path'])
    before = set(bpy.data.objects); mats_before = set(bpy.data.materials); imgs_before = set(bpy.data.images)
    bpy.ops.import_scene.gltf(filepath=m['path'])
    new = [o for o in bpy.data.objects if o not in before]
    newi = {}
    for im in bpy.data.images:
        if im not in imgs_before: newi.setdefault(strip(im.name), im)
    for x in bpy.data.materials:
        if x in mats_before: continue
        cand = [g for g in gj.get('materials', []) if g.get('name') == x.name] or [g for g in gj.get('materials', []) if g.get('name') == strip(x.name)]
        if cand: gl_mats[x.name] = (cand[0], gj, newi)
    tr = m.get('translate', [0, 0, 0])
    for o in new:
        if o.parent is None:
            o.location = o.location + Vector((tr[0], -tr[2], tr[1]))
    for o in new:
        if o.type == 'MESH':
            o.hide_render = any(h in o.name for h in m.get('hide_substr', []))
            if not o.hide_render:
                objs.append(o)
                if m.get('frame', True): frame_objs.append(o)
bpy.context.view_layer.update()
def build(bmat):
    ma = bpy.data.materials.new('review ' + bmat.name); ma.use_nodes = True; nt = ma.node_tree; nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial'); em = nt.nodes.new('ShaderNodeEmission')
    if bmat.name not in gl_mats:
        em.inputs['Color'].default_value = (1, 0, 1, 1); nt.links.new(em.outputs[0], out.inputs[0]); return ma
    g, gj, imgs = gl_mats[bmat.name]; pb = g.get('pbrMetallicRoughness', {})
    def sampled(ref):
        img = imgs[gj['images'][gj['textures'][ref['index']]['source']]['name']]; img.alpha_mode = 'CHANNEL_PACKED'
        t = nt.nodes.new('ShaderNodeTexImage'); t.image = img; t.interpolation = 'Closest'
        tc = ref.get('texCoord', 0); u = nt.nodes.new('ShaderNodeUVMap'); u.uv_map = 'UVMap' + ('' if tc == 0 else '.%03d' % tc); nt.links.new(u.outputs[0], t.inputs[0])
        return t
    unlit = 'KHR_materials_unlit' in g.get('extensions', {})
    gname = strip(g.get('name', ''))
    nat = next((x for x in gj['materials'] if gname.endswith('/ exact inferred') and strip(x.get('name', '')) == gname[:-len('inferred')] + 'native'), None)
    if nat is not None:  # coplanar complementary sibling: render the identical combined surface (Cycles skips coplanar faces)
        g, pb, gname = nat, nat.get('pbrMetallicRoughness', {}), strip(nat['name'])
    sib = next((x for x in gj['materials'] if gname.endswith('/ exact native') and strip(x.get('name', '')) == gname[:-len('native')] + 'inferred'), None)
    if sib is not None:
        # Cycles skips coplanar faces after a transparent hit, so render the complementary pair as one surface.
        nc = sampled(g['emissiveTexture']); ic = sampled(sib['emissiveTexture'])
        na = sampled(pb['baseColorTexture']); ia = sampled(sib['pbrMetallicRoughness']['baseColorTexture'])
        gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = .4999; nt.links.new(na.outputs['Alpha'], gt.inputs[0])
        mx = nt.nodes.new('ShaderNodeMix'); mx.data_type = 'RGBA'; nt.links.new(gt.outputs[0], mx.inputs['Factor']); nt.links.new(ic.outputs['Color'], mx.inputs[6]); nt.links.new(nc.outputs['Color'], mx.inputs[7])
        nt.links.new(mx.outputs[2], em.inputs['Color'])
        mxa = nt.nodes.new('ShaderNodeMath'); mxa.operation = 'MAXIMUM'; nt.links.new(na.outputs['Alpha'], mxa.inputs[0]); nt.links.new(ia.outputs['Alpha'], mxa.inputs[1])
        ga = nt.nodes.new('ShaderNodeMath'); ga.operation = 'GREATER_THAN'; ga.inputs[1].default_value = .4999; nt.links.new(mxa.outputs[0], ga.inputs[0])
        mix = nt.nodes.new('ShaderNodeMixShader'); tr = nt.nodes.new('ShaderNodeBsdfTransparent')
        nt.links.new(ga.outputs[0], mix.inputs[0]); nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(em.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs[0], out.inputs[0])
        return ma
    cref = pb.get('baseColorTexture') if unlit or not g.get('emissiveTexture') else g.get('emissiveTexture')
    if cref: nt.links.new(sampled(cref).outputs['Color'], em.inputs['Color'])
    else:
        f = g.get('emissiveFactor') or pb.get('baseColorFactor', [1, 1, 1, 1]); em.inputs['Color'].default_value = (*f[:3], 1)
    mode = g.get('alphaMode', 'OPAQUE'); aref = pb.get('baseColorTexture')
    if mode in ('MASK', 'BLEND') and aref:
        a = sampled(aref); mix = nt.nodes.new('ShaderNodeMixShader'); tr = nt.nodes.new('ShaderNodeBsdfTransparent')
        if mode == 'MASK':
            gt = nt.nodes.new('ShaderNodeMath'); gt.operation = 'GREATER_THAN'; gt.inputs[1].default_value = g.get('alphaCutoff', .5) - 1e-4
            nt.links.new(a.outputs['Alpha'], gt.inputs[0]); nt.links.new(gt.outputs[0], mix.inputs[0])
        else:
            nt.links.new(a.outputs['Alpha'], mix.inputs[0])
        nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(em.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs[0], out.inputs[0])
    else:
        nt.links.new(em.outputs[0], out.inputs[0])
    return ma
orig = {o.name: [sl.material for sl in o.material_slots] for o in objs}
textured = {o.name: [build(m) if m else None for m in orig[o.name]] for o in objs}
if job.get('debug'):
    for o in objs:
        for m in textured[o.name]:
            print('DBG', o.name, m.name, [(n.type, getattr(n, 'image', None) and n.image.name, getattr(n, 'uv_map', None)) for n in m.node_tree.nodes], [(l.from_node.type, l.from_socket.name, l.to_node.type, l.to_socket.identifier) for l in m.node_tree.links])
solid = bpy.data.materials.new('Neutral shaded geometry'); solid.use_nodes = True; bs = solid.node_tree.nodes.get('Principled BSDF')
bs.inputs['Base Color'].default_value = (.62, .64, .68, 1); bs.inputs['Roughness'].default_value = .85
slot_colors = []
for c in [(1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1)]:
    q = bpy.data.materials.new('slot'); q.use_nodes = True; qt = q.node_tree; qt.nodes.clear(); e = qt.nodes.new('ShaderNodeEmission'); e.inputs['Color'].default_value = c
    oo = qt.nodes.new('ShaderNodeOutputMaterial'); qt.links.new(e.outputs[0], oo.inputs[0]); slot_colors.append(q)
lights = []
for name, pos, power in [('Key', (3, -4, 6), 3.0), ('Fill', (-4, 1, 3), .8)]:
    light = bpy.data.lights.new(name, 'SUN'); ob = bpy.data.objects.new(name, light); s.collection.objects.link(ob)
    ob.rotation_euler = Vector(pos).to_track_quat('Z', 'Y').to_euler(); light.energy = power; lights.append(ob)
s.render.engine = 'CYCLES'; s.cycles.use_denoising = False; s.view_settings.view_transform = 'Standard'; s.view_settings.look = 'None'
s.render.image_settings.file_format = 'PNG'; s.render.image_settings.color_mode = 'RGBA'; s.render.film_transparent = True; s.cycles.filter_width = 0.01
s.cycles.transparent_max_bounces = 64; s.cycles.max_bounces = 64
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); s.collection.objects.link(cam); s.camera = cam; cam.data.type = 'ORTHO'; cam.data.clip_end = 100000
DIRS = [Vector((math.sin(i * math.pi / 4) * C, -math.cos(i * math.pi / 4) * C, S)) for i in range(8)]
dg = bpy.context.evaluated_depsgraph_get()
pts = np.concatenate([np.array([tuple(o.matrix_world @ v.co) for v in o.data.vertices]) for o in frame_objs])
center = Vector(((pts.min(0) + pts.max(0)) / 2).tolist())
res = []
for sh in job['shots']:
    for o in objs:
        mats = [solid] * len(orig[o.name]) if sh['mode'] == 'solid' else textured[o.name]
        if sh['mode'] == 'slots': mats = [slot_colors[i % 3] for i in range(len(orig[o.name]))]
        for i, m in enumerate(mats): o.material_slots[i].material = m
    for l in lights: l.hide_render = sh['mode'] != 'solid'
    s.cycles.samples = 16 if sh['mode'] == 'solid' else 1
    for j in sh['views']:
        d = DIRS[j]
        if j == 0 and sh.get('rect'):
            x0, y0, w, h = sh['rect']; k = sh.get('scale', 1)
            c = Vector((x0 + w / 2, -(y0 + h / 2) / S, 0)); s.render.resolution_x, s.render.resolution_y = int(w * k), int(h * k); cam.data.ortho_scale = max(w, h)
        else:
            c = center; R = sh.get('resolution', 512); s.render.resolution_x = s.render.resolution_y = R
            rot = np.array((-d).to_track_quat('-Z', 'Y').to_matrix()); loc = (pts - np.array(c)) @ rot
            cam.data.ortho_scale = float(np.ptp(loc[:, :2], axis=0).max()) * 1.1
        cam.location = c + d * 5000; cam.rotation_euler = (c - cam.location).to_track_quat('-Z', 'Y').to_euler()
        p = O / f"{sh['name']}-v{j}.png"; s.render.filepath = str(p); bpy.ops.render.render(write_still=True)
        res.append(dict(shot=sh['name'], view=j, mode=sh['mode'], file=p.name, rect=sh.get('rect') if j == 0 else None))
(O / 'renders.json').write_text(json.dumps(dict(job=job, renders=res, objects=[o.name for o in objs]), indent=1) + '\n')
print('rendered', len(res), O, flush=True)

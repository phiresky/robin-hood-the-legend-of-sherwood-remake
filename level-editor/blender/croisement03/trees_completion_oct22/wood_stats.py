"""Unknown-wood estimate of a saved .blend WITHOUT rendering (no render slot). Never saves.
blender --background --factory-startup <file.blend> --python wood_stats.py -- <job.json> <out.json>
Same sampling as render_saved.py: 24 fixed barycentric samples per wood triangle, nearest texel,
alpha==0 -> unknown, weighted by world triangle area."""
import bpy, sys, json, hashlib
import numpy as np
job, out = sys.argv[sys.argv.index('--') + 1:]
job = json.load(open(job)); WOOD = set(job['wood_materials'])
assert hashlib.sha256(open(bpy.data.filepath, 'rb').read()).hexdigest() == job['model_sha256']
bary = np.random.default_rng(0).dirichlet((1, 1, 1), 24)
res = {'model': bpy.data.filepath, 'model_sha256': job['model_sha256'], 'objects': {}}
A = U = 0.0
for o in bpy.context.scene.objects:
    if o.type != 'MESH' or o.hide_render or not o.data.uv_layers: continue
    me = o.data; mw = o.matrix_world; me.calc_loop_triangles()
    for mi, sl in enumerate(o.material_slots):
        m = sl.material
        if m is None or m.name not in WOOD: continue
        tn = next(n for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image)
        uvm = next((l.from_node.uv_map for l in m.node_tree.links if l.to_node == tn and l.from_node.type == 'UVMAP'), None)
        uvl = me.uv_layers[uvm] if uvm else me.uv_layers.active
        W, H = tn.image.size; px = np.array(tn.image.pixels[:]).reshape(H, W, 4)
        a = u = 0.0; n = 0
        for t in me.loop_triangles:
            if t.material_index != mi: continue
            n += 1; P = [mw @ me.vertices[v].co for v in t.vertices]; ar = ((P[1] - P[0]).cross(P[2] - P[0])).length / 2
            q = bary @ np.array([uvl.data[l].uv[:] for l in t.loops])
            xi = np.clip((q[:, 0] % 1 * W).astype(int), 0, W - 1); yi = np.clip((q[:, 1] % 1 * H).astype(int), 0, H - 1)
            a += ar; u += ar * float((px[yi, xi, 3] <= 0).mean())
        res['objects'][o.name] = {'triangles': n, 'world_area': a, 'unknown_area': u}; A += a; U += u
res.update(wood_world_area=A, wood_unknown_area_estimate=U, wood_unknown_fraction_estimate=U / A if A else None,
           known_bark_texels=None)
json.dump(res, open(out, 'w'), indent=1); print('STATS_OK', out)

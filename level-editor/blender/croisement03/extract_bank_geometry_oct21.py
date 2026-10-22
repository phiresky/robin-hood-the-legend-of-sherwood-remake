"""Dump the saved bank worker's meshes, materials, UVs and review cameras to an npz (read-only).

Arguments after ``--``: worker.blend out.npz out.json pool
The blend is hash-guarded before and after; nothing is saved.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
import numpy as np

worker, out_npz, out_json, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out_npz.exists() and not out_json.exists()
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
pin = sha(worker)


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out_npz.parent).free >= 10 * 1024 ** 3, 'disk reserve'
    assert sha(worker) == pin


guard()
acquire(directory=pool)
try:
    bpy.ops.wm.open_mainfile(filepath=str(worker.resolve()))
    s = bpy.context.scene
    arrays = {}
    meta = {'model_sha256': pin, 'objects': [], 'cameras': {}, 'materials': {}}
    for o in s.objects:
        if o.type == 'CAMERA':
            meta['cameras'][o.name] = {'matrix_world': [list(r) for r in o.matrix_world], 'type': o.data.type,
                                       'ortho_scale': o.data.ortho_scale}
            continue
        if o.type != 'MESH':
            meta['objects'].append({'name': o.name, 'type': o.type, 'matrix_world': [list(r) for r in o.matrix_world]})
            continue
        me = o.data
        n = len(me.vertices)
        co = np.zeros(n * 3, np.float64)
        me.vertices.foreach_get('co', co)
        co = co.reshape(-1, 3)
        M = np.array(o.matrix_world)
        world = co @ M[:3, :3].T + M[:3, 3]
        loops = np.zeros(len(me.loops), np.int64)
        me.loops.foreach_get('vertex_index', loops)
        ls = np.zeros(len(me.polygons), np.int64)
        me.polygons.foreach_get('loop_start', ls)
        lt = np.zeros(len(me.polygons), np.int64)
        me.polygons.foreach_get('loop_total', lt)
        mi = np.zeros(len(me.polygons), np.int64)
        me.polygons.foreach_get('material_index', mi)
        uvs = {}
        for u in me.uv_layers:
            a = np.zeros(len(me.loops) * 2, np.float64)
            u.data.foreach_get('uv', a)
            uvs[u.name] = a.reshape(-1, 2)
        key = o.name
        arrays[key + '|local'] = co
        arrays[key + '|world'] = world
        arrays[key + '|loops'] = loops
        arrays[key + '|loop_start'] = ls
        arrays[key + '|loop_total'] = lt
        arrays[key + '|material_index'] = mi
        for un, a in uvs.items():
            arrays[key + '|uv|' + un] = a
        slots = [sl.material.name if sl.material else None for sl in o.material_slots]
        meta['objects'].append({'name': o.name, 'type': 'MESH', 'matrix_world': [list(r) for r in o.matrix_world],
                                'material_slots': slots, 'uv_layers': [u.name for u in me.uv_layers],
                                'active_uv': me.uv_layers.active.name if me.uv_layers.active else None,
                                'parent': o.parent.name if o.parent else None, 'hide_render': o.hide_render,
                                'collections': [c.name for c in o.users_collection],
                                'custom_props': {k: str(o[k]) for k in o.keys()}})
    for m in bpy.data.materials:
        nodes = []
        if m.use_nodes:
            for nd in m.node_tree.nodes:
                row = {'type': nd.type, 'name': nd.name}
                if nd.type == 'TEX_IMAGE' and nd.image:
                    row['image'] = nd.image.name
                    row['size'] = list(nd.image.size)
                    row['packed'] = nd.image.packed_file is not None
                    row['filepath'] = nd.image.filepath
                    row['interpolation'] = nd.interpolation
                nodes.append(row)
        meta['materials'][m.name] = {'nodes': nodes, 'users': m.users}
    meta['world'] = s.world.name if s.world else None
    meta['render'] = {'engine': s.render.engine}
    np.savez_compressed(out_npz, **arrays)
    out_json.write_text(json.dumps(meta, indent=1) + '\n')
    guard()
finally:
    release()

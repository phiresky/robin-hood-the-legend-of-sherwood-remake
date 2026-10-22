"""Import the read-only installed Croisement03 terrain and neighbour models near the bank and dump
world-space triangles (npz) for contact/intersection checks. Nothing is written to the library.

Arguments after ``--``: library_root out.npz out.json pool
Each placement is stored whole (key = placement id) and per mesh (key = 'placement|mesh').
Placement convention checked against the bank worker: Blender world = (dx, -dy/S, dz/C) + glTF node data.
"""
import sys, json, hashlib, shutil, math
from pathlib import Path
import bpy
import numpy as np

lib, out_npz, out_json, pool = map(Path, sys.argv[sys.argv.index('--') + 1:])
assert not out_npz.exists() and not out_json.exists()
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out_npz.parent).free >= 10 * 1024 ** 3, 'disk reserve'


scene_json = lib / 'scenes/croisement03.rhlos-map.json'
scene = json.loads(scene_json.read_text())
sources = {a['id']: a for a in scene['assetSources']}
wanted = []
for p in scene['placements']:
    t = p['transform']
    aid = p['assets'][0]
    if aid not in sources:
        continue
    near = t['dx'] < 760 and t['dy'] < 640
    named = aid in ('croisement03-tree-12', 'croisement03-tree-13', 'croisement03-tree-14', 'croisement03-timber-bridge')
    if (near or named) and aid not in ('croisement03-group-052', 'croisement03-group-053', 'croisement03-group-054',
                                         'croisement03-group-094', 'croisement03-group-095', 'croisement03-group-096'):
        wanted.append((p['id'], aid, t))
# The current installed bank models are imported too, to verify the placement convention.
checks = [(p['id'], p['assets'][0], p['transform']) for p in scene['placements']
          if p['assets'][0] in ('croisement03-group-094', 'croisement03-group-052')]
terrain = scene['sceneAssets'][0]

guard()
acquire(directory=pool)
try:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    arrays = {}
    meta = {'scene_sha256': sha(scene_json), 'assets': []}

    def load(label, path, offset):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(path))
        new = [o for o in bpy.data.objects if o not in before]
        tris = []
        names = []
        for o in new:
            if o.type != 'MESH':
                continue
            dg = bpy.context.evaluated_depsgraph_get()
            me = o.evaluated_get(dg).to_mesh()
            me.calc_loop_triangles()
            co = np.zeros(len(me.vertices) * 3)
            me.vertices.foreach_get('co', co)
            co = co.reshape(-1, 3)
            M = np.array(o.matrix_world)
            co = co @ M[:3, :3].T + M[:3, 3] + offset
            lt = np.zeros(len(me.loop_triangles) * 3, np.int64)
            me.loop_triangles.foreach_get('vertices', lt)
            tris.append(co[lt.reshape(-1, 3)])
            names.append(o.name)
            arrays[label + '|' + o.name] = tris[-1].astype(np.float32)
            o.evaluated_get(dg).to_mesh_clear()
        for o in new:
            bpy.data.objects.remove(o, do_unlink=True)
        T = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
        arrays[label] = T.astype(np.float32)
        row = {'label': label, 'path': str(path), 'sha256': sha(path), 'meshes': names, 'triangles': len(T),
               'offset': list(map(float, offset))}
        if len(T):
            row['bounds'] = [T.reshape(-1, 3).min(0).tolist(), T.reshape(-1, 3).max(0).tolist()]
        meta['assets'].append(row)
        print(label, row.get('bounds'), flush=True)

    load('terrain', lib / terrain['model'], np.zeros(3))
    for pid, aid, t in wanted + checks:
        off = np.array([t['dx'], -t['dy'] / S, t.get('dz', 0) / C])
        load(pid, lib / sources[aid]['model'], off)
        guard()
    np.savez_compressed(out_npz, **arrays)
    out_json.write_text(json.dumps(meta, indent=1) + '\n')
finally:
    release()

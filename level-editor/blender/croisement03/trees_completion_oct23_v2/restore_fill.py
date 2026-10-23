"""Apply the baked Tree02-09 bark only behind the approved original source shader (private).

Adapted from restart2_restore_hub_wood_source.py (same composition: new 'Inferred wood fill' UV +
packed inferred RGB image feeding a new emission into mix input 1; the approved original known
shader, UVs, images, geometry and the crown are byte/structure exact). Generalized to any number of
wood objects. Added residual step (Net01 precedent): texels INSIDE the baked UV islands that the
bake left unfilled (provenance 0) take the colour of the nearest generated/protected texel of the
same atlas; neutral grey is never a fill source. Counts are recorded.
Holds ONE shared FIFO render slot; run under prlimit --as=8589934592.
blender --background --factory-startup --python restore_fill.py -- <tree 2..9>
"""
import sys, hashlib, shutil, json
from pathlib import Path
import bpy, numpy as np
from scipy.ndimage import distance_transform_edt
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from refinement_workspace import _geometry
from evidence_io import sha, write_json
sys.path.insert(0, str(Path(__file__).resolve().parent))
from uvcov import coverage
V2 = Path(__file__).resolve().parents[1]
TREE = int(sys.argv[sys.argv.index('--') + 1]); assert TREE in range(2, 10)
ASSET = f'croisement03-tree-{TREE:02}'
B = V2 / 'trees' / f'tree{TREE:02}' / 'wood-input'


def digest(im): return hashlib.sha256(np.asarray(im.pixels[:], np.float32).tobytes()).hexdigest()
def shape(o): return ([tuple(v.co) for v in o.data.vertices], [tuple(f.vertices) for f in o.data.polygons], tuple(x for row in o.matrix_world for x in row))





def main():
    out = B / 'source-restored-fill-v1'; assert not out.exists(); assert shutil.disk_usage(ROOT).free >= 10 * 1024**3
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        baked_dir = B / 'packet/experiment/baked-projection-v1'; baked = baked_dir / 'worker.blend'
        layer = json.loads((baked_dir / 'layer-0.json').read_text()); prov = {o['object']: o['texel_provenance'] for o in layer['objects']}
        bpy.ops.wm.open_mainfile(filepath=str(baked)); data = {}; residual = []
        for o in bpy.context.scene.objects:
            if o.type != 'MESH' or o.get('asset_group') != ASSET: continue
            used = {f.material_index for f in o.data.polygons}; assert len(used) == 1
            mat = o.data.materials[used.pop()]; tex = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE'); uvnode = next(n for n in mat.node_tree.nodes if n.type == 'UVMAP'); im = tex.image
            W, H = im.size; px = np.asarray(im.pixels[:], np.float32).reshape(H, W, 4).copy()
            p = prov[o.name]; assert sha(p['path']) == p['sha256']; own = np.load(p['path'])['ownership']; assert own.shape == (H, W)
            uvl = o.data.uv_layers[uvnode.uv_map]; o.data.calc_loop_triangles()
            uvs = {l: tuple(uvl.data[l].uv) for t in o.data.loop_triangles for l in t.loops}
            cov = coverage(uvs, [tuple(t.loops) for t in o.data.loop_triangles], W, H)
            good = (own == 1) | (own == 2) | (own == 3)
            hole = cov & (own == 0)
            if hole.any():
                assert good.any()
                _, (iy, ix) = distance_transform_edt(~good, return_indices=True)
                px[hole] = px[iy[hole], ix[hole]]
            residual.append(dict(object=o.name, atlas=[W, H], island_texels=int(cov.sum()), unfilled_in_island=int(hole.sum()),
                                 generated=int((own == 2).sum()), protected=int((own == 1).sum()), extrapolated=int((own == 3).sum())))
            data[o.name] = dict(shape=shape(o), uv=[tuple(x.uv) for x in uvl.data], size=(W, H), pixels=px.ravel(), colorspace=im.colorspace_settings.name)
        assert data
        bpy.ops.wm.open_mainfile(filepath=str(B / 'normalized.blend')); scene = bpy.data.scenes['Croisement03 Refinement']; bpy.context.window.scene = scene
        scene.render.threads_mode = 'FIXED'; scene.render.threads = 2
        wood_names = {o.name for o in scene.objects if o.type == 'MESH' and o.get('asset_group') == ASSET}
        assert wood_names == set(data), (wood_names, set(data))
        originals = {im.name: digest(im) for im in bpy.data.images if im.has_data}
        crown = {o.name: _geometry(o, protect_appearance=True) for o in scene.objects if o.type == 'MESH' and o.name not in data}; proof = []
        for name, row in data.items():
            o = bpy.data.objects[name]; assert shape(o) == row['shape']
            old_uv = {u.name: [tuple(x.uv) for x in u.data] for u in o.data.uv_layers}; geom = _geometry(o); uv = o.data.uv_layers.new(name='Inferred wood fill')
            for item, value in zip(uv.data, row['uv']): item.uv = value
            im = bpy.data.images.new(name + ' inferred wood RGB', width=row['size'][0], height=row['size'][1], alpha=True)
            im.colorspace_settings.name = row['colorspace']; im.pixels.foreach_set(row['pixels']); im.update(); im.pack(); slots = {}
            for face in o.data.polygons:
                old = face.material_index
                if old not in slots:
                    mat = o.data.materials[old].copy(); mat.name += ' / inferred bark'; nodes = mat.node_tree.nodes; links = mat.node_tree.links
                    mix = next(n for n in nodes if n.type == 'MIX_SHADER')
                    assert mix.inputs[1].links[0].from_node.type == 'BSDF_PRINCIPLED'; assert mix.inputs[2].links[0].from_node.type == 'EMISSION'
                    tex = nodes.new('ShaderNodeTexImage'); tex.image = im; tex.interpolation = 'Linear'; u = nodes.new('ShaderNodeUVMap'); u.uv_map = uv.name
                    emit = nodes.new('ShaderNodeEmission'); emit.inputs['Strength'].default_value = 1
                    links.new(u.outputs['UV'], tex.inputs['Vector']); links.new(tex.outputs['Color'], emit.inputs['Color']); links.new(emit.outputs[0], mix.inputs[1])
                    slots[old] = len(o.data.materials); o.data.materials.append(mat)
                face.material_index = slots[old]
            assert geom == _geometry(o); assert old_uv == {u.name: [tuple(x.uv) for x in u.data] for u in o.data.uv_layers if u.name in old_uv}
            proof.append(dict(object=name, original_uv_exact=True, geometry_exact=True, original_known_shader_retained=True))
        assert originals == {im.name: digest(im) for im in bpy.data.images if im.name in originals}
        assert crown == {o.name: _geometry(o, protect_appearance=True) for o in scene.objects if o.name in crown}
        out.mkdir(); bpy.context.preferences.filepaths.save_version = 0; bpy.ops.wm.save_as_mainfile(filepath=str(out / 'worker.blend'), compress=True)
        write_json(out / 'transfer.json', dict(status='PASS structural transfer; native and visual review pending', model_sha256=sha(out / 'worker.blend'),
                   baked_model_sha256=sha(baked), source_model_sha256=sha(B / 'normalized.blend'), original_images_exact=True, crown_exact=True,
                   objects=proof, residual_fill=residual, residual_rule='in-island unfilled texels <- nearest generated/protected texel of the same atlas'))
        print('RESTORE_OK', json.dumps(residual))
    finally:
        release()


if __name__ == '__main__':
    main()

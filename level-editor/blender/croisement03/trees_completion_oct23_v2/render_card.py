"""Appearance-card renders of a restored Tree02-09 wood model (private; no approval implied).

blender --background --factory-startup --python render_card.py -- <tree 2..9>
Opens trees/treeNN/wood-input/source-restored-fill-v1/worker.blend (never saved), hides every
non-wood object (crown policy W: only the wood is published), renders 8 views with the model's OWN
emission shaders (Cycles, transparent film; view 0 = original game camera direction, 35 deg, then
45 deg orbit) in two modes:
  textured : as saved
  residual : inferred-bark texels that the bake left unfilled inside UV islands (filled from the
             nearest texel) tinted magenta, generated texels unchanged
One shared FIFO render slot; run under prlimit --as=8589934592.
"""
import sys, json, math, hashlib, shutil
from pathlib import Path
import bpy, numpy as np
from mathutils import Vector
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(Path(__file__).resolve().parent)]
from render_slots import acquire, release
from uvcov import coverage
V2 = Path(__file__).resolve().parents[1]
TREE = int(sys.argv[sys.argv.index('--') + 1]); ASSET = f'croisement03-tree-{TREE:02}'
B = V2 / 'trees' / f'tree{TREE:02}' / 'wood-input'


def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    model = B / 'source-restored-fill-v1/worker.blend'; transfer = json.loads((B / 'source-restored-fill-v1/transfer.json').read_text())
    assert sha(model) == transfer['model_sha256']
    out = V2 / 'renders' / f'tree{TREE:02}'; out.mkdir(parents=True, exist_ok=False); assert shutil.disk_usage(out).free > 11 * 1024**3
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        bpy.ops.wm.open_mainfile(filepath=str(model), load_ui=False)
        s = bpy.data.scenes['Croisement03 Refinement']; bpy.context.window.scene = s
        layer = json.loads((B / 'packet/experiment/baked-projection-v1/layer-0.json').read_text()); prov = {o['object']: o['texel_provenance'] for o in layer['objects']}
        wood = [o for o in s.objects if o.type == 'MESH' and o.get('asset_group') == ASSET]
        for o in s.objects:
            if o.type == 'MESH' and o not in wood: o.hide_render = True
            if o.type in ('LIGHT', 'CAMERA'): o.hide_render = True
        swaps = []
        for o in wood:
            uvl = o.data.uv_layers['Inferred wood fill']; o.data.calc_loop_triangles()
            im = bpy.data.images[o.name + ' inferred wood RGB']; W, H = im.size
            own = np.load(prov[o.name]['path'])['ownership']
            cov = coverage({l: tuple(uvl.data[l].uv) for t in o.data.loop_triangles for l in t.loops}, [tuple(t.loops) for t in o.data.loop_triangles], W, H)
            hole = cov & (own == 0)
            px = np.asarray(im.pixels[:], np.float32).reshape(H, W, 4).copy(); px[hole] = [1, 0, 1, 1]
            alt = bpy.data.images.new(im.name + ' residual', width=W, height=H, alpha=True); alt.colorspace_settings.name = im.colorspace_settings.name
            alt.pixels.foreach_set(px.ravel()); alt.update(); swaps.append((im, alt))
        s.render.engine = 'CYCLES'; s.cycles.samples = 16; s.cycles.use_denoising = False; s.cycles.transparent_max_bounces = 64; s.cycles.max_bounces = 64
        s.view_settings.view_transform = 'Standard'; s.view_settings.look = 'None'; s.render.film_transparent = True
        s.render.image_settings.file_format = 'PNG'; s.render.image_settings.color_mode = 'RGBA'; s.render.resolution_x = s.render.resolution_y = 384; s.render.resolution_percentage = 100
        cam = bpy.data.objects.new('card cam', bpy.data.cameras.new('card cam')); s.collection.objects.link(cam); s.camera = cam; cam.data.type = 'ORTHO'; cam.data.clip_end = 100000
        dg = bpy.context.evaluated_depsgraph_get()
        pts = np.concatenate([np.array([tuple(o.matrix_world @ v.co) for v in o.data.vertices]) for o in wood]); lo, hi = pts.min(0), pts.max(0); center = Vector(((lo + hi) / 2).tolist())
        S, C = math.sin(math.radians(35)), math.cos(math.radians(35)); DIRS = [Vector((math.sin(i * math.pi / 4) * C, -math.cos(i * math.pi / 4) * C, S)) for i in range(8)]
        dist = float(np.linalg.norm(hi - lo)) * 2 + 100; renders = []
        for mode in ('textured', 'residual'):
            for node_tree in [m.node_tree for m in bpy.data.materials if m.use_nodes]:
                for n in node_tree.nodes:
                    if n.type == 'TEX_IMAGE':
                        for im, alt in swaps:
                            if mode == 'residual' and n.image == im: n.image = alt
                            elif mode == 'textured' and n.image == alt: n.image = im
            for j, d in enumerate(DIRS):
                rot = np.array((-d).to_track_quat('-Z', 'Y').to_matrix()); loc = (pts - np.array(center)) @ rot
                cam.data.ortho_scale = float(np.ptp(loc[:, :2], axis=0).max()) * 1.08; cam.location = center + d * dist; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler()
                f = out / f'view-{j}-{mode}.png'; s.render.filepath = str(f); bpy.ops.render.render(write_still=True)
                renders.append(dict(file=f.name, view=j, mode=mode, sha256=sha(f)))
        assert sha(model) == transfer['model_sha256']
        (out / 'renders.json').write_text(json.dumps(dict(model=str(model), model_sha256=sha(model), wood_objects=[o.name for o in wood], renders=renders), indent=1) + '\n')
        print('CARD_RENDER_OK', out)
    finally:
        release()


if __name__ == '__main__':
    main()

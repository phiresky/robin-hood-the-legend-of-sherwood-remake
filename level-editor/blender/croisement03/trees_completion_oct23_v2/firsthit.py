"""Native-camera first-hit guard: approved model vs candidate (no per-tree configuration).

Generalizes restart2_hub_wood_native.py / restart2_hub_filled_native.py: same ray (oblique
orthographic, 35 deg, map-pixel origin), same texel rule (first TEX_IMAGE on the face's
material sampled through UV map 'UVMap' = the original source texture; alpha > .5 is a known
texel; foliage objects are see-through at alpha <= .5, wood stops and is 'unknown').
Box = the candidate's projected bounds clipped to the map. PASS requires every pixel whose
approved first hit is a known texel to keep the exact RGBA and kind in the candidate.
Holds ONE shared FIFO render slot. Run under prlimit --as=8589934592.
blender --background --factory-startup --python firsthit.py -- <approved.blend> <candidate.blend> <out dir>
"""
import sys, math, json, shutil
from pathlib import Path
import bpy, numpy as np
from PIL import Image
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from evidence_io import sha, write_json
SIN, COS = math.sin(math.radians(35)), math.cos(math.radians(35))
RAY = Vector((0, -COS, SIN))


def is_foliage(o):
    g = str(o.get('asset_group', '')) + ' ' + o.name
    return 'fragment' in g or 'foliage' in g.lower() or 'crown context' in g


def load(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False)
    rows = []
    for obj in [o for o in bpy.context.scene.objects if o.type == 'MESH' and not o.hide_render]:
        mesh = obj.data; mesh.calc_loop_triangles(); vs = [obj.matrix_world @ v.co for v in mesh.vertices]; ts = list(mesh.loop_triangles)
        if not ts: continue
        tree = BVHTree.FromPolygons(vs, [list(t.vertices) for t in ts], all_triangles=True)
        texs = []
        for m in mesh.materials:
            node = next((n for n in m.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image), None) if m and m.use_nodes else None
            texs.append(None if node is None else np.asarray(node.image.pixels[:], np.float32).reshape(node.image.size[1], node.image.size[0], 4))
        rows.append((obj.name, tree, vs, ts, mesh.uv_layers['UVMap'], texs, is_foliage(obj)))
    return rows


def bounds(rows):
    pts = np.array([tuple(v) for r in rows for v in r[2]])
    sx = pts[:, 0]; sy = -SIN * pts[:, 1] - COS * pts[:, 2]
    return [max(0, int(math.floor(sx.min())) - 2), max(0, int(math.floor(sy.min())) - 2), min(1408, int(math.ceil(sx.max())) + 2), min(960, int(math.ceil(sy.max())) + 2)]


def cast(rows, box):
    w, h = box[2] - box[0], box[3] - box[1]
    rgba = np.zeros((h, w, 4), np.uint8); kind = np.zeros((h, w), np.uint8); exhausted = 0
    for yy in range(h):
        for xx in range(w):
            origin = Vector((box[0] + xx + .5, -(box[1] + yy + .5) / SIN, 0)) + RAY * 10000
            for step in range(256):
                hits = []
                for i, (name, t, vs, ts, uv, texs, fol) in enumerate(rows):
                    p, n, f, d = t.ray_cast(origin, -RAY)
                    if p is not None: hits.append((d, i, p, n, f))
                if not hits: break
                d, i, p, n, f = min(hits, key=lambda r: r[0]); name, t, vs, ts, uv, texs, fol = rows[i]; tri = ts[f]; tex = texs[tri.material_index]
                u = barycentric_transform(p, *[vs[j] for j in tri.vertices], *[Vector((*uv.data[j].uv, 0)) for j in tri.loops])
                inside = tex is not None and 0 <= u.x < 1 and 0 <= u.y < 1
                pixel = tex[min(tex.shape[0] - 1, int(u.y * tex.shape[0])), min(tex.shape[1] - 1, int(u.x * tex.shape[1]))] if inside else np.zeros(4)
                if pixel[3] > .5 and (fol or n.dot(RAY) > 0):
                    rgba[yy, xx] = np.rint(pixel * 255).astype(np.uint8); kind[yy, xx] = 2 if fol else 1; break
                if not fol:
                    rgba[yy, xx] = [100, 100, 100, 255]; kind[yy, xx] = 3; break
                origin = p - RAY * .002
            else:
                exhausted += 1
    return rgba, kind, exhausted


def main():
    approved, candidate, out = [Path(x) for x in sys.argv[sys.argv.index('--') + 1:]]
    out.mkdir(parents=True, exist_ok=False)
    assert shutil.disk_usage(out).free > 10 * 1024**3
    acquire()
    try:
        avail = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert avail >= 11 * 1024**3, 'RAM reserve'
        ha, hc = sha(approved), sha(candidate)
        rc = load(candidate); box = bounds(rc); c_rgba, c_kind, c_ex = cast(rc, box)
        ra = load(approved); a_rgba, a_kind, a_ex = cast(ra, box)
        known = (a_kind == 1) | (a_kind == 2)
        changed = known & (np.any(a_rgba != c_rgba, axis=2) | (a_kind != c_kind))
        bark_known = a_kind == 1; foliage_known = a_kind == 2
        status = 'PASS known native first hits exact' if not changed.any() and not a_ex and not c_ex else 'HOLD known first-hit change'
        diff = a_rgba.copy(); diff[changed] = [255, 0, 100, 255]
        w, h = box[2] - box[0], box[3] - box[1]
        sheet = Image.new('RGBA', (w * 3, h), (32, 84, 168, 255))
        for k, im in enumerate([a_rgba, c_rgba, diff]): sheet.alpha_composite(Image.fromarray(im), (w * k, 0))
        sheet.resize((w * 6, h * 2), Image.Resampling.NEAREST).save(out / 'firsthit-comparison.png')
        np.savez_compressed(out / 'firsthit-samples.npz', approved_rgba=a_rgba, approved_kind=a_kind, candidate_rgba=c_rgba, candidate_kind=c_kind)
        write_json(out / 'firsthit.json', dict(status=status, approved_model=str(approved), approved_sha256=ha, candidate_model=str(candidate), candidate_sha256=hc,
            box=box, known_bark_pixels=int(bark_known.sum()), known_foliage_pixels=int(foliage_known.sum()), known_changes=int(changed.sum()),
            approved_unknown_wood_pixels=int((a_kind == 3).sum()), candidate_unknown_wood_pixels=int((c_kind == 3).sum()),
            ray_exhaustions=[a_ex, c_ex], changed_pixels=[[int(x + box[0]), int(y + box[1])] for y, x in zip(*np.where(changed))][:200],
            limits=['Native frame-0 first hit only; runtime ordering is checked in the editor.', 'Unknown wood texels are not compared (they are the fill domain).']))
        print('FIRSTHIT', status, int(changed.sum()))
    finally:
        release()


if __name__ == '__main__':
    main()

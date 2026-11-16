"""Independent Blender verification of the bank geometry candidates (read-only).

Arguments after ``--``: approved_worker.blend candidates_dir neighbours.npz library_root source.png out.json pool

1. Source-camera ray casts (BVH, all seven groups together) through the centre of every assigned
   pixel, for the approved worker and the candidate: hit object/face, exact-source sub-face
   identity (via the re-indexed atlas layout), corner-UV interpolation at the hit, nearest atlas
   texel RGBA versus the original art. The candidate must match the approved worker per pixel.
2. Contact: per object minimum z, loose mesh islands and whether each island touches the ground
   plane (z <= 0.05) or another bank group; floating islands are listed.
3. Intersections: BVH overlap of every candidate object against every neighbour mesh (installed
   library models placed in the scene) and against the other bank groups.
4. Gameplay: descriptors are not modified by this revision. For each walkable descriptor
   surface of groups 052/053/054 the candidate top is sampled by vertical rays on a 4-unit grid
   inside the surface polygon and compared to the descriptor height (approved worker too).
"""
import sys, json, hashlib, shutil, math
from pathlib import Path
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

args = sys.argv[sys.argv.index('--') + 1:]
approved, cand_dir, neigh_npz, lib, source, out, pool = map(Path, args)
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release
from PIL import Image

S, C = math.sin(math.radians(35)), math.cos(math.radians(35))
VIEW = Vector((0, C, -S))
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
NAMES = ['Candidate bank 52', 'Candidate bank 53', 'Candidate bank 54', 'building-094.001', 'building-095.001',
         'building-096.001', 'building-097.001']
GROUP_OF = dict(zip(NAMES, ['052', '053', '054', '094', '095', '096', '097']))


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'


def world_mesh(o):
    me = o.data
    V = [o.matrix_world @ v.co for v in me.vertices]
    F = [list(p.vertices) for p in me.polygons]
    return V, F


def bvh_of(o):
    V, F = world_mesh(o)
    return BVHTree.FromPolygons(V, F, all_triangles=False, epsilon=0.0)


def raycast_pixels(path, layout_path, atlas, src, pixels):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    sc = bpy.context.scene
    objs = [sc.objects[n] for n in NAMES]
    trees = [bvh_of(o) for o in objs]
    lay = json.loads(Path(layout_path).read_text())
    W, H = lay['size']
    tiles = {}
    for t in lay['tiles']:
        tiles[(t['name'], t['face'])] = t
    res = {}
    for (x, y) in pixels:
        sx, sy = x + 0.5, y + 0.5
        # point with screen (sx, sy) at depth -5000 (in front of everything)
        d = -5000.0
        p = Vector((sx, -sy * S + d * C, -sy * C - d * S))
        best = None
        for o, tr in zip(objs, trees):
            hit = tr.ray_cast(p, VIEW)
            if hit[0] is not None and (best is None or hit[3] < best[3]):
                best = (o, hit[0], hit[2], hit[3])
        if best is None:
            res[(x, y)] = None
            continue
        o, loc, fi, dist = best
        t = tiles.get((o.name, fi))
        if t is None:
            res[(x, y)] = (o.name, fi, None)
            continue
        me = o.data
        poly = me.polygons[fi]
        uvl = me.uv_layers.active.data
        pts = [o.matrix_world @ me.vertices[v].co for v in poly.vertices]
        uvs = [uvl[l].uv for l in poly.loop_indices]
        # interpolate UV on the containing fan triangle
        uv = None
        for k in range(1, len(pts) - 1):
            from mathutils.geometry import barycentric_transform, intersect_point_tri
            if intersect_point_tri(loc, pts[0], pts[k], pts[k + 1]) is not None or k == len(pts) - 2:
                bt = barycentric_transform(loc, pts[0], pts[k], pts[k + 1], Vector((uvs[0][0], uvs[0][1], 0)),
                                           Vector((uvs[k][0], uvs[k][1], 0)), Vector((uvs[k + 1][0], uvs[k + 1][1], 0)))
                uv = (bt[0], bt[1])
                if intersect_point_tri(loc, pts[0], pts[k], pts[k + 1]) is not None:
                    break
        ax = min(W - 1, max(0, int(math.floor(uv[0] * W))))
        ay = min(H - 1, max(0, int(math.floor((1 - uv[1]) * H))))
        rgba = tuple(int(c) for c in atlas[ay, ax])
        res[(x, y)] = (o.name, t.get('approved_worker_face', fi), rgba == tuple(int(c) for c in src[y, x]))
    return res


guard()
acquire(directory=pool)
try:
    guard()
    pins = {str(p): sha(p) for p in [approved, cand_dir / 'combined.blend', cand_dir / 'atlas-layout.json', neigh_npz, source,
                                     approved.parent / 'atlas-layout.json', approved.parent / 'exact-native-stone-atlas.png']}
    atlas = np.array(Image.open(approved.parent / 'exact-native-stone-atlas.png').convert('RGBA'))
    assert np.array_equal(atlas, np.array(Image.open(cand_dir / 'exact-native-stone-atlas.png').convert('RGBA')))
    src = np.array(Image.open(source).convert('RGBA'))
    lay = json.loads((approved.parent / 'atlas-layout.json').read_text())
    pixels = set()
    owners = {}
    for t in lay['tiles']:
        blk = atlas[t['ay']:t['ay'] + t['h'], t['ax']:t['ax'] + t['w']]
        ys, xs = np.nonzero(blk[:, :, 3] > 0)
        for yy, xx in zip(ys, xs):
            key = (int(t['l'] + xx), int(t['t'] + yy))
            pixels.add(key)
            owners.setdefault(key, set()).add((t['name'], t['face']))
    pixels = sorted(pixels)
    ra = raycast_pixels(approved, approved.parent / 'atlas-layout.json', atlas, src, pixels)
    guard()
    rc = raycast_pixels(cand_dir / 'combined.blend', cand_dir / 'atlas-layout.json', atlas, src, pixels)
    guard()
    same = sum(1 for p in pixels if ra[p] == rc[p])
    own_a = sum(1 for p in pixels if ra[p] and ra[p][2] is not None and (ra[p][0], ra[p][1]) in owners[p])
    own_c = sum(1 for p in pixels if rc[p] and rc[p][2] is not None and (rc[p][0], rc[p][1]) in owners[p])
    rgb_a = sum(1 for p in pixels if ra[p] and ra[p][2])
    rgb_c = sum(1 for p in pixels if rc[p] and rc[p][2])
    diffs = [[p[0], p[1], str(ra[p]), str(rc[p])] for p in pixels if ra[p] != rc[p]]
    worse = [d for d in diffs if not (rc[(d[0], d[1])] and rc[(d[0], d[1])][2])]
    # a different sub-face/edge-neighbour of the owning tile with the identical exact RGBA is an
    # edge tie, not a change of the shown pixel
    exact_both = sum(1 for p in pixels if ra[p] and ra[p][2] and rc[p] and rc[p][2])
    raycast = {'assigned_pixels': len(pixels), 'identical_hit_and_rgba_result': same,
               'owning_exact_face_hit_approved': own_a, 'owning_exact_face_hit_candidate': own_c,
               'atlas_rgba_equals_original_approved': rgb_a, 'atlas_rgba_equals_original_candidate': rgb_c,
               'exact_rgba_in_both': exact_both,
               'differences': diffs, 'differences_not_exact_in_candidate': worse}
    # contact, islands, intersections, gameplay on the candidate
    bpy.ops.wm.open_mainfile(filepath=str(cand_dir / 'combined.blend'))
    sc = bpy.context.scene
    objs = {n: sc.objects[n] for n in NAMES}
    trees = {n: bvh_of(o) for n, o in objs.items()}
    nz = np.load(neigh_npz)
    neigh = {}
    for k in nz.files:
        if '|' not in k or k.startswith('group-000|building-097') or k.startswith('group-052') or k.startswith('group-094') or k.startswith('terrain'):
            continue
        T = nz[k].astype(np.float64)
        V = [Vector(v) for v in T.reshape(-1, 3)]
        F = [[3 * i, 3 * i + 1, 3 * i + 2] for i in range(len(T))]
        neigh[k] = BVHTree.FromPolygons(V, F, all_triangles=True)
    inter = {}
    for n, tr in trees.items():
        row = {}
        for k, nt in neigh.items():
            ov = tr.overlap(nt)
            if ov:
                row[k] = len(ov)
        for m, t2 in trees.items():
            if m != n:
                ov = tr.overlap(t2)
                if ov:
                    row['bank:' + m] = len(ov)
        inter[n] = row
    def contact_of(objs, trees):
        contact = {}
        for n, o in objs.items():
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bm.transform(o.matrix_world)
            bm.verts.ensure_lookup_table()
            comps = []
            seen = set()
            for v in bm.verts:
                if v.index in seen or not v.link_faces:
                    continue
                stack = [v]
                comp = []
                seen.add(v.index)
                while stack:
                    a_ = stack.pop()
                    comp.append(a_)
                    for e in a_.link_edges:
                        b_ = e.other_vert(a_)
                        if b_.index not in seen:
                            seen.add(b_.index)
                            stack.append(b_)
                comps.append(comp)
            comps.sort(key=len, reverse=True)
            main = comps[0]
            mainV = [a_.co.copy() for a_ in main]
            mainF = []
            idx = {a_.index: i for i, a_ in enumerate(main)}
            for f in bm.faces:
                if f.verts[0].index in idx:
                    mainF.append([idx[x.index] for x in f.verts])
            main_tree = BVHTree.FromPolygons(mainV, mainF)
            islands = []
            for comp in comps:
                zs = [a_.co.z for a_ in comp]
                on_ground = min(zs) <= 0.05
                touches = None
                if not on_ground and comp is not main:
                    for label, t2 in [('own main island', main_tree)] + [(m, t3) for m, t3 in trees.items() if m != n]:
                        if any(t2.find_nearest(a_.co, 0.5)[0] is not None for a_ in comp[::max(1, len(comp) // 50)]):
                            touches = label
                            break
                islands.append({'vertices': len(comp), 'min_z': min(zs), 'max_z': max(zs), 'on_ground': on_ground,
                                'touches': touches})
            bm.free()
            contact[n] = {'min_z': min(i['min_z'] for i in islands), 'islands': len(islands),
                          'main_island_on_ground': islands[0]['on_ground'],
                          'floating_islands': [i for i in islands[1:] if not i['on_ground'] and i['touches'] is None],
                          'attached_islands': len([i for i in islands[1:] if i['touches'] is not None])}
        return contact

    contact = contact_of(objs, trees)
    # gameplay walk surfaces
    scene_json = json.loads((lib / 'scenes/croisement03.rhlos-map.json').read_text())
    place = {p['assets'][0]: p['transform'] for p in scene_json['placements']}
    walk = {}

    def sample(tree_map, surf, t):
        poly = np.array(surf['polygon'], float)
        hts = np.array(surf['height'], float)
        from matplotlib.path import Path as MPath
        path = MPath(poly)
        lo, hi = poly.min(0), poly.max(0)
        gx, gy = np.meshgrid(np.arange(lo[0], hi[0], 4.0), np.arange(lo[1], hi[1], 4.0))
        g = np.c_[gx.ravel(), gy.ravel()]
        g = g[path.contains_points(g)]
        # descriptor height: inverse-distance interpolation of the polygon vertex heights
        dev = []
        for q in g:
            w = 1 / np.maximum(np.linalg.norm(poly - q, axis=1), 1e-3) ** 2
            hz = float((w * hts).sum() / w.sum())
            X = t['dx'] + q[0]
            Yb = -(t['dy'] + q[1]) / S
            best = None
            for tr in tree_map.values():
                hit = tr.ray_cast(Vector((X, Yb, 400.0)), Vector((0, 0, -1)))
                if hit[0] is not None and (best is None or hit[0].z > best):
                    best = hit[0].z
            if best is not None:
                dev.append(best * C - hz)
        dev = np.array(dev)
        return {'samples': int(len(g)), 'hits': int(len(dev)),
                'abs_dev_game_units': {'median': float(np.median(np.abs(dev))) if len(dev) else None,
                                       'p95': float(np.percentile(np.abs(dev), 95)) if len(dev) else None,
                                       'max': float(np.abs(dev).max()) if len(dev) else None}}

    cand_tree = {n: trees[n] for n in NAMES[:3]}
    for gid in ['052', '053', '054']:
        d = json.loads((lib / f'3d-assets/croisement03/croisement03-group-{gid}/asset.json').read_text())
        t = place[f'croisement03-group-{gid}']
        for surf in d['gameplay']['surfaces']:
            walk[surf['id']] = {'candidate': sample(cand_tree, surf, t)}
    bpy.ops.wm.open_mainfile(filepath=str(approved))
    sc = bpy.context.scene
    appr_all = {n: bvh_of(sc.objects[n]) for n in NAMES}
    appr_tree = {n: appr_all[n] for n in NAMES[:3]}
    contact_approved = contact_of({n: sc.objects[n] for n in NAMES}, appr_all)
    inter_approved = {}
    for n, tr in appr_all.items():
        row = {}
        for k, nt in neigh.items():
            ov = tr.overlap(nt)
            if ov:
                row[k] = len(ov)
        for m, t2 in appr_all.items():
            if m != n:
                ov = tr.overlap(t2)
                if ov:
                    row['bank:' + m] = len(ov)
        inter_approved[n] = row
    for gid in ['052', '053', '054']:
        d = json.loads((lib / f'3d-assets/croisement03/croisement03-group-{gid}/asset.json').read_text())
        t = place[f'croisement03-group-{gid}']
        for surf in d['gameplay']['surfaces']:
            walk[surf['id']]['approved'] = sample(appr_tree, surf, t)
    forbidden = [k for n in inter for k in inter[n] if k.startswith('group-033|') or 'tree-1' in k or 'timber-bridge' in k]
    rep = {'status': 'RECORDED', 'pins': pins, 'raycast': raycast, 'intersections': inter,
           'intersections_approved_worker': inter_approved, 'forbidden_intersections': forbidden,
           'contact': contact, 'contact_approved_worker': contact_approved, 'walk_surfaces': walk,
           'notes': ['Ray casts through pixel centres along the source view direction; BVH first hit across the seven groups.',
                     'Overlap counts are BVH triangle-pair intersections (surface contact or interpenetration).',
                     'Walk-surface descriptor heights interpolated by inverse distance from polygon vertex heights.']}
    out.write_text(json.dumps(rep, indent=1, default=str) + '\n')
    print(json.dumps({k: v for k, v in raycast.items() if k not in ('differences', 'differences_not_exact_in_candidate')}))
    print('forbidden', forbidden)
    guard()
finally:
    release()

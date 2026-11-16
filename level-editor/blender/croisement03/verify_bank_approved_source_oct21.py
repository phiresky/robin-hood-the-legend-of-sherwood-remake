"""Reopen the approved bank source worker and verify the exact approved source set.

Arguments after ``--``: approved_dir prior_dir proposal_receipt applied_domain held_domain source out_json pool

* approved_dir: copy of the user-approved worker (worker.blend, atlas-layout.json, atlas PNG)
* prior_dir: worker immediately before the approved 5755-pixel extension
* proposal_receipt: receipt listing every accepted (xy, object, face) sample of the extension
* applied_domain: approved 5755-pixel source domain mask
* held_domain: unapproved later candidate domain that must be absent (923 trial)
* source: original covered source art
Checks geometry, packed atlas bytes, UV binding of every tile, and exact RGBA of every sample.
"""
import sys, json, hashlib, shutil
from pathlib import Path
import bpy
import numpy as np
from PIL import Image

args = sys.argv[sys.argv.index('--') + 1:]
approved, prior, proposal, applied, held, source, out, pool = map(Path, args)
assert not out.exists(), out
assert pool.name == 'render-slots' and pool.parent.name == 'lincoln-refinement'
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'refinement'))
from render_slots import acquire, release

sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()


def guard():
    avail = int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))) * 1024
    assert avail >= 10 * 1024 ** 3, 'RAM reserve'
    assert shutil.disk_usage(out.parent).free >= 10 * 1024 ** 3, 'disk reserve'


def geometry_digests():
    rows = {}
    for o in bpy.context.scene.objects:
        if o.type != 'MESH':
            continue
        data = {'vertices': [list(v.co) for v in o.data.vertices], 'polygons': [list(p.vertices) for p in o.data.polygons],
                'matrix': [list(r) for r in o.matrix_world], 'hide_render': o.hide_render,
                'parent': o.parent.name if o.parent else None}
        rows[o.name] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return rows


def atlas_samples(folder):
    layout = json.loads((folder / 'atlas-layout.json').read_text())
    im = np.array(Image.open(folder / 'exact-native-stone-atlas.png').convert('RGBA'))
    rows = {}
    for t in layout['tiles']:
        block = im[t['ay']:t['ay'] + t['h'], t['ax']:t['ax'] + t['w']]
        ys, xs = np.where(block[:, :, 3] > 0)
        for y, x in zip(ys, xs):
            rows[(t['name'], t['face'], int(t['l'] + x), int(t['t'] + y))] = tuple(int(c) for c in block[y, x])
    return layout, im, rows


guard()
acquire(directory=pool)
try:
    guard()
    pins = {str(p): sha(p) for p in [approved / 'worker.blend', approved / 'atlas-layout.json', approved / 'exact-native-stone-atlas.png',
                                       prior / 'worker.blend', prior / 'atlas-layout.json', prior / 'exact-native-stone-atlas.png',
                                       proposal, applied, held, source]}
    src = np.array(Image.open(source).convert('RGBA'))
    applied_mask = np.array(Image.open(applied)) > 0
    held_mask = np.array(Image.open(held)) > 0
    layout, atlas_png, samples = atlas_samples(approved)
    _, _, prior_samples = atlas_samples(prior)
    xy = {(k[2], k[3]) for k in samples}
    prior_xy = {(k[2], k[3]) for k in prior_samples}
    applied_xy = {(int(x), int(y)) for y, x in zip(*np.where(applied_mask))}
    held_xy = {(int(x), int(y)) for y, x in zip(*np.where(held_mask))}
    accepted = json.loads(proposal.read_text())['accepted']
    accepted_xy = {tuple(r['xy']) for r in accepted}
    checks = {}
    checks['approved_minus_prior_equals_applied_domain'] = (xy - prior_xy) == applied_xy
    checks['prior_retained'] = prior_xy <= xy and all(samples.get(k) == v for k, v in prior_samples.items())
    checks['receipt_accepted_equals_applied_domain'] = accepted_xy == applied_xy and len(accepted) == len(applied_xy)
    checks['accepted_object_face_present'] = all((r['object'], r['face'], *r['xy']) in samples for r in accepted)
    checks['held_923_absent'] = not (xy & held_xy)
    checks['rgba_exact_to_source'] = all(v == tuple(int(c) for c in src[k[3], k[2]]) for k, v in samples.items())

    bpy.ops.wm.open_mainfile(filepath=str((approved / 'worker.blend').resolve()))
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    material = bpy.data.materials['Private exact-source stone atlas']
    node = next(n for n in material.node_tree.nodes if n.type == 'TEX_IMAGE')
    image = node.image
    w, h = image.size
    packed = np.array(image.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1]
    packed = np.round(packed * 255).astype(np.int16)
    checks['packed_atlas_dimensions'] = [w, h] == list(layout['size']) == [atlas_png.shape[1], atlas_png.shape[0]]
    checks['packed_atlas_is_packed'] = image.packed_file is not None
    checks['packed_atlas_rgba_equal_png'] = bool(np.array_equal(packed, atlas_png.astype(np.int16)))
    uv_errors = 0
    material_errors = 0
    for t in layout['tiles']:
        o = scene.objects[t['name']]
        p = o.data.polygons[t['face']]
        if o.material_slots[p.material_index].material != material:
            material_errors += 1
        for li in p.loop_indices:
            v = o.matrix_world @ o.data.vertices[o.data.loops[li].vertex_index].co
            S, C = 0.573576436351046, 0.819152044288992
            expect = ((t['ax'] + v.x - t['l']) / w, 1 - (t['ay'] - v.y * S - v.z * C - t['t']) / h)
            got = o.data.uv_layers.active.data[li].uv
            if abs(got[0] - expect[0]) > 1e-5 or abs(got[1] - expect[1]) > 1e-5:
                uv_errors += 1
    checks['tile_faces_use_atlas_material'] = material_errors == 0
    checks['tile_uvs_match_source_projection'] = uv_errors == 0
    digests = geometry_digests()
    inventory = {}
    for o in scene.objects:
        if o.type != 'MESH':
            continue
        slots = [s.material.name if s.material else None for s in o.material_slots]
        counts = {}
        for p in o.data.polygons:
            counts[slots[p.material_index] if slots else None] = counts.get(slots[p.material_index] if slots else None, 0) + 1
        inventory[o.name] = {'vertices': len(o.data.vertices), 'faces': len(o.data.polygons), 'material_face_counts': counts,
                             'atlas_tile_faces': sum(1 for t in layout['tiles'] if t['name'] == o.name),
                             'hide_render': o.hide_render, 'uv_layers': [u.name for u in o.data.uv_layers]}
    cameras = sorted(o.name for o in scene.objects if o.type == 'CAMERA')
    ok = all(checks.values())
    report = {'status': 'PASS_APPROVED_5755_SOURCE_ASSIGNMENT_APPLIED_EXACTLY' if ok else 'FAIL',
              'approved_card': 'croisement03-bank-exposed-stone-source-extension',
              'approved_model_sha256': sha(approved / 'worker.blend'),
              'pins': pins, 'checks': checks,
              'counts': {'face_samples': len(samples), 'unique_source_pixels': len(xy), 'prior_unique_source_pixels': len(prior_xy),
                         'approved_new_source_pixels': len(xy - prior_xy), 'applied_domain_pixels': len(applied_xy),
                         'receipt_accepted': len(accepted), 'held_923_overlap': len(xy & held_xy),
                         'tiles': len(layout['tiles']), 'uv_errors': uv_errors},
              'geometry_objects': digests, 'inventory': inventory, 'cameras': cameras,
              'limits': ['Source assignment scope only; geometry and inferred appearance are not approved by this check.',
                         'The 923-pixel later candidate is verified absent and remains a separate pending decision.']}
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'status': report['status'], 'checks': checks, 'counts': report['counts']}))
    assert ok
finally:
    release()

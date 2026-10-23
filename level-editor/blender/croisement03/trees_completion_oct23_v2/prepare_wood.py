"""Round 2: prepare one approved Tree02-09 woody surface for its approved bark-fill input.

Adapted from level-editor/blender/croisement03/restart2_prepare_hub_wood.py (same library calls,
same checks); differences: output under this lane, Oct 12 path relocation re-verified by hash,
Tree08 starts from the root-reviewed metadata-only derivative e6df0192 (approved 1d778f8c tags its
stems asset_group croisement03-tree-09), Tree05 authored stems get the visual-only scenery node
name scenery-tree05-observed-stem (approved owner-mapping card: authored, no obstacle/gameplay).
Holds ONE shared FIFO render slot. Run under prlimit --as=8589934592.
blender --background --factory-startup --python prepare_wood.py -- <tree 2..9>
"""
import sys, json, hashlib, shutil, io
from pathlib import Path
import bpy, numpy as np
from PIL import Image
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
sys.path[:0] = [str(ROOT / 'level-editor/refinement'), str(ROOT / 'level-editor/refinement/blender')]
from render_slots import acquire, release
from refinement_workspace import prepare, modified, _geometry
from evidence_io import sha, write_json
B = ROOT / 'level-editor/work/active/croisement03/restart2'
V2 = Path(__file__).resolve().parents[1]
APPROVAL = V2.parent / 'trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json'
APPROVAL_SHA = 'c9adaa04c4275c86a4af08473e2aa488800574bc1237717531b48ff1fe8702aa'
TREE08_DERIVATIVE = B / 'tree08-metadata-derivative-v2/worker.blend'
TREE08_DERIVATIVE_SHA = 'e6df0192515641e919b330d8a3c0c0132ed9bb0d57aed56a02d2b1201706cda6'
AUTHORED = {'authored-tree05-observed-stem': 'scenery-tree05-observed-stem'}


def remap(p):
    return Path(str(p).replace('/level-editor/work/croisement03-refinement/', '/level-editor/work/active/croisement03/'))


def triangle_signature(objects):
    rows = []
    for o in objects:
        m = o.data; m.calc_loop_triangles(); layers = sorted(m.uv_layers, key=lambda x: x.name)
        for tri in m.loop_triangles:
            corners = []
            for vi, li in zip(tri.vertices, tri.loops):
                corners.append((tuple(round(float(x), 5) for x in o.matrix_world @ m.vertices[vi].co),
                                tuple((uv.name, tuple(round(float(x), 7) for x in uv.data[li].uv)) for uv in layers)))
            rows.append((tuple(sorted(corners)), m.materials[tri.material_index].name))
    return sorted(rows)


def prove_packed_bark(objects, mask):
    """Bind the (unpinned) bark mask to the actual approved packed image bytes."""
    source = Image.open(B.parent / 'baseline/covered.png').convert('RGBA'); domain = Image.open(mask).convert('L'); box = domain.getbbox(); assert box
    expected = source.crop(box); expected.putalpha(domain.crop(box)); expected = np.array(expected); records = {}
    for obj in objects:
        for index in {face.material_index for face in obj.data.polygons}:
            material = obj.data.materials[index]; assert material and material.use_nodes
            nodes = [n for n in material.node_tree.nodes if n.type == 'TEX_IMAGE']; assert len(nodes) == 1
            node = nodes[0]; image = node.image; assert image and image.packed_file
            data = bytes(image.packed_file.data); actual = np.array(Image.open(io.BytesIO(data)).convert('RGBA'))
            assert actual.shape == expected.shape and np.array_equal(actual, expected), 'Bark domain differs from approved packed RGBA'
            assert node.interpolation == 'Closest' and node.extension == 'CLIP'
            records[image.name] = dict(packed_sha256=hashlib.sha256(data).hexdigest(), size=list(image.size), material=material.name)
    assert records
    return dict(status='PASS exact approved packed RGBA equals native crop with this alpha domain', mask=str(mask), mask_sha256=sha(mask),
                crop_box=list(box), pixels=int(np.count_nonzero(np.array(domain))), images=records)


def main(tree):
    assert tree in range(2, 10)
    asset = f'croisement03-tree-{tree:02}'
    assert sha(APPROVAL) == APPROVAL_SHA
    approval = json.loads(APPROVAL.read_text())
    card = next(c for c in approval['cards'] if c['id'] == f'croisement03-tree{tree:02}-wood-fill-input')
    assert card['decision'] == 'APPROVED'
    archive = B / 'approved-hub-v17-v23-plus-two-v1'
    decision = json.loads((archive / 'verified-scope.json').read_text())
    assert sha(archive / 'user-approval.json') == decision['receipt_sha256']
    member = decision['effective_assets'][asset]
    approved = remap(member['model']); assert sha(approved) == member['model_sha256'], 'Approved geometry drift'
    source = approved
    if tree == 8:
        review = json.loads((B / 'tree08-metadata-derivative-v2/root-review.json').read_text())
        assert review['status'] == 'PASS_METADATA_DERIVATION_ONLY' and review['source_model_sha256'] == member['model_sha256']
        assert review['derivative_sha256'] == TREE08_DERIVATIVE_SHA == sha(TREE08_DERIVATIVE)
        source = TREE08_DERIVATIVE
    masks = [p for p, h in decision['verified_files'].items() if f'tree{tree:02}-bark-proposal-' in p and p.endswith('/proposed-bark.png')]
    assert len(masks) <= 1; packed_binding = not masks
    if packed_binding:
        assert tree in (2, 8, 9); mask = B / f'tree{tree:02}-bark-proposal-v1/proposed-bark.png'; assert mask.is_file()
    else:
        mask = remap(masks[0]); assert sha(mask) == decision['verified_files'][masks[0]], 'Bark mask drift'
    assert shutil.disk_usage(ROOT).free > 10 * 1024**3
    out = V2 / 'trees' / f'tree{tree:02}' / 'wood-input'; out.mkdir(parents=True, exist_ok=False); acquire()
    try:
        available = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:'))) * 1024
        assert available >= 10 * 1024**3 + 1 * 1024**3, 'RAM reserve (10 GiB + ~1 GiB job)'
        bpy.ops.wm.open_mainfile(filepath=str(source)); bpy.context.preferences.filepaths.save_version = 0
        scene = bpy.context.scene; scene.name = 'Croisement03 Refinement'; scene.render.threads_mode = 'FIXED'; scene.render.threads = 2
        collection = bpy.data.collections.new('Croisement03 Working'); scene.collection.children.link(collection)
        wood = [o for o in scene.objects if o.type == 'MESH' and o.get('asset_group') == asset]; assert wood
        protected_objects = [o for o in scene.objects if o.type == 'MESH' and o not in wood]; assert protected_objects
        renamed = []
        for o in wood:
            if o.get('source_node') in AUTHORED:
                renamed.append(dict(object=o.name, old=o['source_node'], new=AUTHORED[o['source_node']])); o['source_node'] = AUTHORED[o['source_node']]
        if packed_binding:
            write_json(out / 'packed-bark-domain-binding.json', prove_packed_bark(wood, mask))
        protected = {o.name: _geometry(o, protect_appearance=True) for o in protected_objects}
        images = {im.name: hashlib.sha256(np.asarray(im.pixels[:], np.float32).tobytes()).hexdigest() for im in bpy.data.images if im.has_data}
        before = triangle_signature(wood)
        groups = {node: [o for o in wood if o.get('source_node') == node] for node in sorted({o['source_node'] for o in wood})}
        joined = []
        for node, group in groups.items():
            assert node.startswith('building-') or node.startswith('scenery-'), node
            bpy.ops.object.select_all(action='DESELECT')
            for o in group: o.select_set(True)
            stem = group[0]; bpy.context.view_layer.objects.active = stem
            if len(group) > 1: bpy.ops.object.join()
            stem['source_node'] = node; stem['asset_group'] = asset; collection.objects.link(stem); joined.append(stem)
        assert triangle_signature(joined) == before, 'World geometry, UV or material changed while joining'
        assert protected == {o.name: _geometry(o, protect_appearance=True) for o in protected_objects}
        assert images == {im.name: hashlib.sha256(np.asarray(im.pixels[:], np.float32).tobytes()).hexdigest() for im in bpy.data.images if im.name in images}
        bpy.ops.wm.save_as_mainfile(filepath=str(out / 'normalized.blend'), compress=True)
        write_json(out / 'normalization.json', dict(
            status='PASS exact world triangles/UV/materials and protected appearance', approved_model=str(approved),
            approved_model_sha256=member['model_sha256'], start_model=str(source), start_model_sha256=sha(source),
            normalized_model_sha256=sha(out / 'normalized.blend'), source_nodes=list(groups), triangles=len(before),
            protected_objects=list(protected), all_images_rgba_exact=True, scenery_node_renames=renamed, geometry_scope=member,
            receipt_sha256=decision['receipt_sha256'], fill_input_approval=dict(receipt=str(APPROVAL), sha256=APPROVAL_SHA, card=card['id'])))
        inventory = json.loads((B.parent / 'baseline/masks/manifest.json').read_text())
        for row in inventory['masks']: row['png'] = str(B.parent / 'baseline/masks' / row['png'])
        index = max(r['index'] for r in inventory['masks']) + 1; count = int(np.count_nonzero(np.array(Image.open(mask))))
        inventory['masks'].append(dict(index=index, layer=0, layer_index=index, png=str(mask), box_top_left=[0, 0], box_size=list(Image.open(mask).size),
                                       authored=True, mask_type=0, obstacle_indices=[int(n.rsplit('-', 1)[1]) for n in groups if n.startswith('building-')]))
        write_json(out / 'mask-inventory.json', inventory)
        write_json(out / 'source-masks.json', dict(version=1, mask_inventory=str(out / 'mask-inventory.json'), projections={'exterior': dict(
            state='Exact bound observed bark domain; all other artwork excluded', source_sha256=sha(B.parent / 'baseline/covered.png'),
            assignments=[dict(reviewed=True, asset_group=asset, mask_indices=[index])])}))
        workspace = out / 'asset'
        prepare(workspace, asset_id=asset, scene_name=scene.name, collection_name=collection.name, source_path=B.parent / 'baseline/covered.png',
                grouping_manifest=(V2 / 'catalog/catalog-tree05-owner-mapping.json') if tree == 5 else (B.parent / 'catalog.json'), inventory_path=(V2 / 'catalog/inventory-tree05-owner-mapping.json') if tree == 5 else (B.parent / 'inventory/inventory.json'), review_path=(V2 / 'catalog/grouping-review-tree05-owner-mapping.json') if tree == 5 else (B.parent / 'grouping-review.json'),
                source_mask_manifest=out / 'source-masks.json', width=384, height=384, framing_padding=1.25,
                lighting=dict(toward_sun=[-.45, -.55, .70], ambient=.22, diffuse=.78, shadow_epsilon=.05))
        modified(workspace)
        assert sha(approved) == member['model_sha256'] and sha(source) == (TREE08_DERIVATIVE_SHA if tree == 8 else member['model_sha256'])
        write_json(out / 'prepared.json', dict(status='Private input prepared under approved fill-input card', asset_id=asset, approved_model_sha256=member['model_sha256'],
                                               workspace=str(workspace), bark_domain=str(mask), bark_pixels=count, protected_crown_exact=True,
                                               approval_receipt_sha256=decision['receipt_sha256'], fill_input_receipt_sha256=APPROVAL_SHA,
                                               limits=['No new geometry or source ownership.', 'No auxiliary references (not in the approved input card).']))
    finally:
        release()


if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:]; assert len(args) == 1; main(int(args[0]))

"""Prepare additive preservation records for five already-installed scoped assets."""
import copy
import hashlib
import json
import os
import struct
import numpy as np
from PIL import Image
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
A = ROOT / 'level-editor/work/active/croisement03'
B = A / 'recovery-oct12-v1'
T = B / 'root-trio-metadata-transfer-oct20-v1'
OUT = B / 'trio-final-retention-v1'
PREFIX = Path('installed-trio-oct20-v1')
CANONICAL = '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


baseline = B / 'tree18-live-proof-retention-v1/retention.json'
assert sha(baseline) == '2a7138d08dda4cae7b9a3cbf35d09efcaa26073cc76bd4ac9b2743126dcfa319'
old = json.loads(baseline.read_text())
merged = copy.deepcopy(old)
rows = []
mapping = {}


def retain(p, role):
    p = p.resolve()
    if str(p) in mapping:
        return mapping[str(p)]
    rel = PREFIX / 'bundle' / p.relative_to(ROOT)
    dest = OUT / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        os.link(p, dest)
    assert sha(dest) == sha(p)
    record = dict(path=str(rel), sha256=sha(p), bytes=p.stat().st_size, role=role)
    rows.append(record)
    mapping[str(p)] = record
    return record


# Verify each selected composite against its locally protected source pixels.
protection = []
for generation in sorted((T / 'selected-source-packet').rglob('generation.json')):
    experiment = generation.parent.parent
    source = np.asarray(Image.open(experiment / 'input.png').convert('RGBA'))
    mask = np.asarray(Image.open(experiment / 'mask.png').convert('RGBA'))
    composite = np.asarray(Image.open(generation.parent / 'generated-preserved.png').convert('RGBA'))
    assert source.shape == mask.shape == composite.shape
    protected = mask[:, :, 3] != 0
    changed = int(np.any(source != composite, axis=2)[protected].sum())
    assert changed == 0
    protection.append({'experiment': str(experiment), 'protected_pixels': int(protected.sum()), 'changed_protected_pixels': changed})
assert len(protection) == 4
OUT.mkdir(parents=True, exist_ok=True)
protection_file = OUT / 'selected-composite-protection-proof.json'
protection_file.write_text(json.dumps(protection, indent=2) + '\n')
retain(protection_file, 'selected_composite_protected_source_check')

# Selected authoring inputs only, excluding API caches and superseded baked models.
for p in sorted((T / 'selected-source-packet').rglob('*')):
    if not p.is_file() or '/api-cache/' in str(p) or '/baked-projection-' in str(p):
        continue
    retain(p, 'selected_synthesis_and_authoring_provenance')
for folder in ['installed-source-packet', 'combined-trio-inferred-crown-candidate-v1']:
    for p in sorted((T / folder).rglob('*')):
        if p.is_file():
            retain(p, 'exact_installed_payload' if folder == 'installed-source-packet' else 'final_partition_provenance')
for name in ['selected-source-packet-transfer.json', 'installed-model-transfer-receipt.json', 'synthesis-input-transfer-receipt.json', 'ground-primary-input-transfer-receipt.json']:
    retain(T / name, 'transfer_hash_proof')
for p in sorted((B / 'trio-final-packed-editables-v1').iterdir()):
    if p.is_file():
        retain(p, 'packed_final_editable_and_reopen_proof')
retain(B / 'trio-retention-editable-inspection-v1.json', 'authoring_input_reopen_proof')
metadata = A / 'root-metadata-oct20-v1/level-editor/work/active'
for rel in [
    'croisement03/restart2/user-approval-v14/user-approval.json',
    'croisement03/restart2/user-approval-v15/user-approval.json',
    'croisement03/restart2/approved-hub-v17-v23-plus-two-v1/user-approval.json',
    'croisement03/restart2/geometry-approval-v13-tree13-local75-v7/user-approval.json',
    'croisement02/restart3-review-batches/next-ground-storehouse-hole-v1/user-approval-ground.json',
    'croisement03/restart2/combined-trio-full-editor-browser-v5/handoff.json',
    'croisement03/restart2/combined-trio-editor-interaction-browser-v1/handoff.json',
]:
    retain(metadata / rel, 'exact_approval_or_scoped_runtime_proof')
for p in sorted((T / 'final-trio-publication-transaction-v1/root-apply-frozen-v2').rglob('*.json')):
    retain(p, 'installed_publication_record')
for name in ['pack_trio_installed_editables.py', 'inspect_trio_retention_sources.py',
             'restart2_partition_inferred_crowns.py', 'restart2_build_combined_trio_stage.py',
             'restart2_tree13_export_composite_v2.py', 'restart2_tree13_export_v2_native.py',
             'restart2_plan_approved_trio_ground.py', 'prepare_trio_retention.py']:
    retain(ROOT / 'level-editor/blender/croisement03' / name, 'recipe')

proof = json.loads((B / 'trio-final-packed-editables-v1/reopen-proof.json').read_text())
assert proof['status'] == 'PASS_INSTALLED_STATIC_SCENE_PACKED_AND_REOPENED'
by_asset = {r['asset']: r for r in proof['rows']}
assets = ['croisement03-tree-12', 'croisement03-tree-13', 'croisement03-tree-14', 'croisement03-terrain', 'croisement03-native-arbre06']
assert not set(assets) & {a['asset_id'] for a in old['assets']}
canonical_pins = [{'path': CANONICAL + '/level-editor/library/' + str(p.relative_to(T / 'installed-source-packet')), 'sha256': sha(p)} for p in sorted((T / 'installed-source-packet').rglob('*')) if p.is_file()]
for asset in assets:
    modelrel = Path('3d-assets') / ('croisement03-native-arbre06' if asset.endswith('native-arbre06') else 'croisement03/' + asset) / 'model.glb'
    source = T / 'installed-source-packet' / modelrel
    record = {'asset_id': asset, 'published_library_entry': 'level-editor/library/' + str(modelrel),
              'published_sha256': sha(source), 'retained_runtime': mapping[str(source.resolve())],
              'retention_scope': 'Exact currently installed scoped asset; not whole-map completion',
              'runtime_verification': 'Historical scoped production-loader and editor-interaction proofs match installed model hashes. Current installed live editor proof is not established by this preservation operation.',
              'whole_map_complete': False}
    if asset in by_asset:
        r = by_asset[asset]
        assert sha(source) == r['source_sha256']
        record['editable'] = mapping[str((ROOT / r['editable']).resolve())]['path']
        record['editable_scope'] = 'Packed installed default-scene import; exact original runtime retained. No byte-identical re-export claim.'
    else:
        record['editable_scope'] = 'Resource-driven source animation: 14 exact editable PNG frames and manifest; the GLB is an empty descriptor, not a mesh.'
        record['appearance_states'] = 'Fourteen retained source animation phases; automatic mission-clock wiring is not proven by prior fixture-clock checks.'
        record['resource_files'] = [v for k, v in mapping.items() if '/installed-source-packet/scenery/' in k]
    if 'tree-' in asset:
        n = asset[-2:]
        version = 'v2' if n == '13' else 'v1'
        base = T / 'selected-source-packet' / f'tree{n}-approved-wood-texture-{version}'
        record['authoring_input'] = mapping[str((base / 'source-restored-fill-v1/worker.blend').resolve())]
        generation = base / 'packet-v1/experiment/generation-short-no-mask-with-lighting-openrouter-with-auxiliary'
    elif asset.endswith('terrain'):
        generation = T / 'selected-source-packet/approved-hub-textures-v1/trio-ground/correction-v3-region-guide/experiment/generation-short-no-mask-with-lighting-openrouter-with-auxiliary'
    else:
        generation = None
    if generation:
        for key, name in [('final_raw_synthesis', 'generated-raw.png'), ('selected_composite', 'generated-preserved.png'), ('generation_settings', 'generation.json')]:
            record[key] = mapping[str((generation / name).resolve())]
        if asset.endswith('terrain'):
            raw = source.read_bytes()
            size = struct.unpack_from('<I', raw, 12)[0]
            gltf = json.loads(raw[20:20 + size])
            binary = raw[28 + size:]
            assert len(gltf['images']) == 1
            view = gltf['bufferViews'][gltf['images'][0]['bufferView']]
            offset = view.get('byteOffset', 0)
            image_sha = hashlib.sha256(binary[offset:offset + view['byteLength']]).hexdigest()
            assert image_sha == record['selected_composite']['sha256']
            record['installed_texture_equals_selected_composite_sha256'] = image_sha
    record['approval_and_publication_evidence'] = [r for r in rows if r['role'] in ['exact_approval_or_scoped_runtime_proof', 'installed_publication_record', 'final_partition_provenance']]
    merged['assets'].append(record)
merged['files'].extend(rows)
merged['status'] = 'PRESERVED_INSTALLED_SUBSET_WITH_SCOPED_VERIFICATION_LIMITS'
merged['whole_map_complete'] = False
merged['limitations'].append('Trees12/13/14, terrain and native-arbre06 preserve exact installed hashes and historical scoped proofs. Automatic native mission clocks and current live-editor verification remain outside this retention addition. Imported final editables preserve reachable geometry and packed image bytes; original authoring inputs and exact runtime exports are also retained.')
assert merged['assets'][:len(old['assets'])] == old['assets']
assert merged['files'][:len(old['files'])] == old['files']
assert merged['external_dependencies'] == old['external_dependencies']
(OUT / 'retention.json').write_text(json.dumps(merged, indent=2) + '\n')
plan = {'status': 'ROOT_REVIEW_REQUIRED_PRESERVATION_ONLY', 'canonical_root': CANONICAL,
        'proof_pins': canonical_pins, 'whole_map_complete': False, 'files': []}
for r in rows:
    p = OUT / r['path']
    plan['files'].append({'source': str(p), 'target': 'level-editor/work/final/croisement03/' + r['path'], 'before': None, 'after': sha(p), 'allow_identical_existing': True})
plan['files'].append({'source': str(OUT / 'retention.json'), 'target': 'level-editor/work/final/croisement03/retention.json', 'before': sha(baseline), 'after': sha(OUT / 'retention.json'), 'allow_identical_existing': False})
(OUT / 'publication-plan.json').write_text(json.dumps(plan, indent=2) + '\n')
(OUT / 'path-map.json').write_text(json.dumps(mapping, indent=2) + '\n')
print({'added_assets': len(assets), 'retained_files': len(rows), 'bytes': sum(r['bytes'] for r in rows), 'old_entries_unchanged': True, 'plan_sha256': sha(OUT / 'publication-plan.json')})

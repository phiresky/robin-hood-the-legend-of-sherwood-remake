"""Build an additive private final-retention overlay; never writes canonical files."""
import copy
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
B = ROOT / 'level-editor/work/active/croisement03/recovery-oct12-v1'
OUT = B / 'tree18-root-publication-v1'
PREFIX = Path('tree18-approved-oct20-v1')
FINAL = OUT / 'final-overlay'


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


baseline = B / 'root-retention-transfer-oct20-v1/retention.json'
assert sha(baseline) == '2e5b430b7dd6a738bd1a7e5b06efda6326eae604d4e9c254ff3633f39c61ee14'
original = json.loads(baseline.read_text())
merged = copy.deepcopy(original)
scoped = json.loads((B / 'tree18-approved-integration-preparation-v1/retention.json').read_text())
rows = []
mapping = {}


def retain(source, role):
    source = Path(source).resolve()
    if str(source) in mapping:
        return mapping[str(source)]
    rel = PREFIX / 'bundle' / source.relative_to(ROOT)
    target = FINAL / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        os.link(source, target)
    assert sha(source) == sha(target)
    record = {'path': str(rel), 'sha256': sha(target), 'bytes': target.stat().st_size, 'role': role}
    rows.append(record)
    mapping[str(source)] = record
    return record


for role, items in scoped['groups'].items():
    for item in items:
        source = Path(item['path'])
        assert sha(source) == item['sha256'], f'Stale retention input: {source}'
        retain(source, role)
for name in ['stage_approved_tree18_partition.py', 'qualify_tree18_unlit_runtime.py', 'assemble_tree18_approved_loops.mjs', 'restage_tree18_qualified_native.py', 'stage_tree18_catalog_row.py']:
    retain(ROOT / 'level-editor/blender/croisement03' / name, 'runtime_reproduction_recipe')
for rel in ['tree18-root-browser-packet-v2/browser-result/artifacts/proof.json', 'tree18-approved-seven-loops-v4/entries.json', 'tree18-approved-seven-loops-v4/source-verification.json', 'tree18-approved-seven-loops-v4/staging-plan.json', 'tree18-approved-seven-loops-v4/catalog-row-proof.json', 'tree18-approved-partition-v2/static-model.glb', 'tree18-approved-partition-v2/native-model.glb', 'tree18-qualified-unlit-native-v1/production-material-preflight.json', 'tree18-qualified-unlit-equivalence-v1/receipt.json']:
    retain(B / rel, 'runtime_and_validation')
# Retain partition inputs and identities; historical approvals remain unchanged.
for folder in ['root-tree18-prior-contract-transfer-oct20-v1', 'root-native-json-transfer-oct20-v1']:
    for source in sorted((B.parent / folder).rglob('*')):
        if source.is_file():
            retain(source, 'runtime_reproduction_input')
for rel in ['3d-assets/croisement03/croisement03-group-033/asset.json', 'scenes/croisement03.rhlos-map.json']:
    retain(B.parent / 'root-canonical-transfer-oct20-v1' / rel, 'prior_source_identity')
entries = json.loads((B / 'tree18-approved-seven-loops-v4/entries.json').read_text())
for entry in entries:
    retain(B / 'tree18-approved-seven-loops-v4/library' / entry['contract']['path'], 'placed_native_contract')
asset = {'asset_id': 'croisement03-group-033', 'display_name': 'Tree18', 'published_library_entry': 'level-editor/library/3d-assets/croisement03/croisement03-group-033/model.glb', 'published_sha256': '794815faacadfddf2a976559a8ce2609b21576743309dff2e749ffad38b62e64', 'native_library_entry': 'level-editor/library/3d-assets/croisement03/croisement03-tree18-native-source-fronts/model.glb', 'native_sha256': 'e490d1491630a8314b05de0c7dd121abb37823e5db679a946e0463bf5e040100', 'native_state_ids': [e['id'] for e in entries], 'appearance_states': 'Static source group033 and native animation4 across seven missions, all fourteen phases verified', 'editable': mapping[str(B / 'tree18-approved-integration-preparation-v1/tree18-approved-editable.blend')]['path'], 'approval_scope': scoped['approval_scope'], 'runtime_derivative': 'Exact RGB/physical-alpha equivalent; source ownership metadata qualified for production loader', 'whole_map_complete': False}
asset['external_runtime_dependencies'] = [{'path': 'level-editor/library/' + row['path'], 'sha256': row['sha256'], 'role': 'published_runtime_dependency'} for row in json.loads((B / 'tree18-approved-seven-loops-v4/staging-plan.json').read_text())['files'] if not row['path'].endswith('/index.json') and not row['path'].startswith('scenes/')]
for role, key in [('generation_outputs','selected_generation_evidence'),('appearance_receipt','approval_evidence')]:
    asset[key] = [mapping[str(Path(i['path']).resolve())] for i in scoped['groups'][role]]
assert not any(a['asset_id'] == asset['asset_id'] for a in merged['assets'])
merged['assets'].append(asset)
merged['files'].extend(rows)
merged['whole_map_complete'] = False
merged['status'] = 'VERIFIED_COMPLETED_SUBSET_WITH_TREE18'
merged['limitations'].append('Tree18 proof is group033 only; failed native load recovery uses explicit source reload, not automatic fallback. Sparse inferred backs remain neutral as approved.')
# Preserve all existing historical references byte-for-byte as JSON values.
assert merged['assets'][:-1] == original['assets']
assert merged['files'][:len(original['files'])] == original['files']
assert merged['external_dependencies'] == original['external_dependencies']
for name, data in [('retention.json',merged),('tree18-path-map.json',mapping)]:
    (FINAL / name).write_text(json.dumps(data,indent=2)+'\n')
plan_path = OUT / 'publication-plan.json'
plan = json.loads(plan_path.read_text())
plan['files'] = [r for r in plan['files'] if not r['target'].startswith('level-editor/work/final/croisement03/')]
for file in sorted(FINAL.rglob('*')):
    if file.is_file():
        rel = file.relative_to(FINAL)
        plan['files'].append({'source':str(file),'target':'level-editor/work/final/croisement03/'+str(rel),'before':sha(baseline) if str(rel)=='retention.json' else None,'after':sha(file),'allow_identical_existing':str(rel)!='retention.json'})
# Retention index last, after its dependencies.
plan['files'].sort(key=lambda r:r['target']=='level-editor/work/final/croisement03/retention.json')
plan['status'] = 'ROOT_REVIEW_REQUIRED_READY_WITH_ADDITIVE_RETENTION'
plan_path.write_text(json.dumps(plan,indent=2)+'\n')
(OUT/'retention-merge-proof.json').write_text(json.dumps({'old_assets':len(original['assets']),'added_assets':1,'old_files':len(original['files']),'added_files':len(rows),'historical_assets_files_external_refs_unchanged':True,'whole_map_complete':False},indent=2)+'\n')
print({'retained_files':len(rows),'publication_files':len(plan['files'])})

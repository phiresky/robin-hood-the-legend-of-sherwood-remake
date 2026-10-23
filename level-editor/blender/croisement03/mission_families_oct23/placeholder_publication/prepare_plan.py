"""Prepare (NOT apply) the guarded LIBRARY publication of the Crossings03 archer01 south-path placeholder mission state.

Approved: round-2 card c3-archer01-placeholder-mission-state (mission-families-oct23-v2/gallery/user-approval-oct23-v1.json,
manifest 135ffcdf...). Two transition contracts (Emb06_FoC_EC, Tac17_FoC_EC; the Tac17 native block uses the approved
CROP_TO_MAP frames) bind the archer01 native patch with ABSENT physical endpoints and static_replacements that hide
croisement03-southwest-state-assembly (sight obstacles 102-105) in both endpoints: natively it never exists in these
missions (message 5001 is never sent). The archer01 3D cover replaces the absent endpoints once its geometry is approved.
Records: resources (identical existing skipped), 2 contracts, retention bundle work/final/croisement03/archer01-placeholder-state-oct23-v1/,
additive retention.json, library/mission-states/index.json LAST (2 new rows).
Usage: python3 prepare_plan.py
"""
import hashlib, json
from pathlib import Path
P = Path(__file__).resolve().parent; W = P.parent; V1 = W.parent / 'mission-families-oct23-v1'; LE = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor'); LIB = LE / 'library'
REL = 'mission-states/croisement03/reviewed-archer01-placeholder-oct23-v1'; RES = 'mission-states/croisement03/resources'
BUNDLE_NAME = 'archer01-placeholder-state-oct23-v1'; FINAL = LE / 'work/final/croisement03'; BUNDLE = FINAL / BUNDLE_NAME
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
def files(d, exclude=()):
    d = Path(d); return [p for p in sorted(d.rglob('*')) if p.is_file() and not any(x in p.relative_to(d).parts for x in exclude)]
APPROVAL = V1 / 'gallery/user-approval-oct23-v2.json'; appr = json.loads(APPROVAL.read_text())
assert any(d['id'] == 'tac17-off-map-frame' and d['decision'] == 'CROP_TO_MAP' for d in appr['decisions'])
APPROVAL2 = W / 'gallery/user-approval-oct23-v1.json'; appr2 = json.loads(APPROVAL2.read_text())
assert appr2['gallery_manifest_sha256'] == sha(W / 'gallery/manifest.json') == '135ffcdf8ddd641366e4a553593d5524d7059a6d3a86093d2a7ee65a7bdeed3e'
assert any(c['id'] == 'c3-archer01-placeholder-mission-state' and c['decision'] == 'APPROVED' for c in appr2['cards'])
man2 = json.loads((W / 'gallery/manifest.json').read_text())
spec = next(c for c in man2['cards'] if c['id'] == 'c3-archer01-placeholder-mission-state')
for e in spec['evidence']: assert sha(e['path']) == e['sha256'], e['path']
st = json.loads((P / 'stage/contracts.json').read_text()); rows_in = st['families']['archer01']['index_rows_proposed']; assert len(rows_in) == 2
records = []
def rec(src, target, kind, old=None):
    records.append(dict(source=str(src), target=str(target), old_sha256=old, new_sha256=sha(src), operation='create' if old is None else 'replace', kind=kind))
skipped = []
for rel, digest in sorted(st['staged_files'].items()):
    src = P / 'stage/library' / rel; assert sha(src) == digest
    t = LIB / rel
    if rel.startswith(RES + '/'):
        if t.exists():
            assert sha(t) == digest, ('existing resource differs', rel); skipped.append(rel); continue
        rec(src, t, 'library_mission_state_resource')
    elif '/contracts/' in rel: continue
    else:
        assert rel.startswith(REL + '/') and not t.exists(), rel
        rec(src, t, 'library_mission_state_aperture_manifest' if rel.endswith('apertures.json') else ('library_mission_state_receiver' if rel.endswith('terrain-apertures.glb') else 'library_mission_state_model'))
for r in rows_in:
    rel = r['contract']['path']; src = P / 'stage/library' / rel; assert sha(src) == r['contract']['sha256'] and not (LIB / rel).exists()
    rec(src, LIB / rel, 'library_mission_state_contract')
# models are the approved bytes
approvals = [APPROVAL, V1 / 'gallery/manifest.json', APPROVAL2, W / 'gallery/manifest.json', W / 'gallery/index.html']
prov = dict(status='PROVENANCE', state_spec=str(W / 'analysis/archer01-placeholder-state.json'), state_spec_sha256=sha(W / 'analysis/archer01-placeholder-state.json'),
            placeholder='croisement03-southwest-state-assembly', no_models=True, no_paid_generation=True)
(P / 'stage/provenance.json').write_text(json.dumps(prov, indent=1) + '\n')
groups = {
    'contracts-stage': (P / 'stage', [P / 'stage/contracts.json', P / 'stage/provenance.json']),
    'crops': (W / 'mounds-publication-v1/crops', files(W / 'mounds-publication-v1/crops')),
    'evidence/state': (W, [W / 'analysis/archer01-placeholder-state.json', W / 'analysis/clearance-archer01.json', V1 / 'analysis/triggers.json']),
    'evidence/scripts-decompiled': (V1 / 'scripts-decompiled', [V1 / 'scripts-decompiled' / n for n in ('Emb03_FoC_MP.ts', 'EmbTut_FoC_EC.ts', 'Emb06_FoC_EC.ts', 'Tac17_FoC_EC.ts')]),
    'approvals': (W, approvals),
    'recipes/round2': (P / 'stage/recipes/round2', files(P / 'stage/recipes/round2')),
    'recipes/publication': (P, [P / 'prepare_plan.py', P / 'execute_transaction.py', P / 'validate_installed.mjs']),
}
for prefix, (root, fs) in groups.items():
    for f in fs:
        assert f.is_file() and not f.is_symlink(), f
        rel = Path(prefix) / (f.parent.parent.name + '-' + f.name if prefix == 'approvals' else f.name if prefix in ('evidence/state',) else (f.relative_to(root) if f.is_relative_to(root) else f.name))
        rec(f, BUNDLE / rel, 'retention_bundle_file')
targets = [r['target'] for r in records]; assert len(set(targets)) == len(targets)
bundle_files = {str(Path(r['target']).relative_to(BUNDLE)): r['new_sha256'] for r in records if r['kind'] == 'retention_bundle_file'}
bm = dict(schema_version=1, map='croisement03', bundle=BUNDLE_NAME, status='ARCHER01_PLACEHOLDER_STATE_PUBLICATION_RETENTION', library_dir=REL,
          contracts={r['id']: r['contract'] for r in rows_in}, approvals={str(a): sha(a) for a in approvals}, files=bundle_files,
          limitations=['Physical archer01 cover absent until its geometry is approved.', 'The Emb03/EmbTut appearance of the obstruction belongs to the cart05 family.', 'No whole-map completion claim.'])
(P / 'stage/bundle-manifest.json').write_text(json.dumps(bm, indent=1) + '\n'); rec(P / 'stage/bundle-manifest.json', BUNDLE / 'retention.json', 'retention_bundle_manifest')
# additive final retention index
RT = FINAL / 'retention.json'; rt_old = sha(RT); rt = json.loads(RT.read_text()); prior_files = len(rt['files'])
rt['files'] = rt['files'] + [dict(path=f'{BUNDLE_NAME}/{k}', sha256=v, bytes=Path(next(r['source'] for r in records if r['target'] == str(BUNDLE / k))).stat().st_size, role='archer01 placeholder state') for k, v in sorted(bundle_files.items())] + \
              [dict(path=f'{BUNDLE_NAME}/retention.json', sha256=sha(P / 'stage/bundle-manifest.json'), bytes=(P / 'stage/bundle-manifest.json').stat().st_size, role='bundle manifest')]
rt['archer01_placeholder_state_oct23_update'] = dict(status='INSTALLED_WITH_LIBRARY_TRANSACTION', parent_retention_sha256=rt_old, bundle=BUNDLE_NAME, added_mission_states=len(rows_in),
                                               added_files=len(rt['files']) - prior_files, prior_file_records_preserved=prior_files, prior_assets_preserved=len(rt['assets']))
(P / 'stage/final-retention.json').write_text(json.dumps(rt, indent=1) + '\n'); rec(P / 'stage/final-retention.json', RT, 'final_retention_index', old=rt_old)
# index LAST
INDEX = LIB / 'mission-states/index.json'; raw = INDEX.read_bytes(); idx = json.loads(raw)
assert (json.dumps(idx, indent=1) + '\n').encode() == raw or (json.dumps(idx, indent=2) + '\n').encode() == raw, 'index formatting not reproducible'
indent = 1 if (json.dumps(idx, indent=1) + '\n').encode() == raw else 2
existing = {e['id'] for e in idx['entries']}; added = []
for r in rows_in:
    assert r['id'] not in existing
    e = dict(id=r['id'], name=f"Crossings03 hidden archer 01 (placeholder hidden) — {r['mission']}", kind='transition', map='Croisement03', mission=r['mission'],
             contract=r['contract'], mission_data=r['mission_data'], level_data=r['level_data'])
    for k in ('mission_data', 'level_data'): assert sha(LIB / e[k]['path']) == e[k]['sha256']
    idx['entries'].append(e); added.append(r['id'])
(P / 'stage/index.json').write_text(json.dumps(idx, indent=indent) + '\n')
assert json.loads((P / 'stage/index.json').read_text())['entries'][:len(json.loads(raw)['entries'])] == json.loads(raw)['entries']
rec(P / 'stage/index.json', INDEX, 'mission_state_index', old=sha(INDEX))
protected = {str(LIB / 'scenes/croisement03.rhlos-map.json'): sha(LIB / 'scenes/croisement03.rhlos-map.json'),
             str(LIB / '3d-assets/croisement03-southwest-state-assembly/model.glb'): sha(LIB / '3d-assets/croisement03-southwest-state-assembly/model.glb')}
for r in rows_in:
    for k in ('mission_data', 'level_data'): protected[str(LIB / r[k]['path'])] = r[k]['sha256']
plan = dict(status='PREPARED_NOT_APPLIED', map='croisement03', family='Croisement03 - hidden archer01 (south-path placeholder state)', library=str(LIB),
            library_dirs=[str(LIB / REL), str(LIB / RES)], final_bundle=str(BUNDLE), final_retention=str(RT), records=records, index_last=True,
            index_rows_added=added, resources_already_present_identical=skipped, live_index_sha256_at_prepare=sha(INDEX), protected=protected,
            proofs=[dict(path=str(a), sha256=sha(a)) for a in approvals],
            counts=dict(records=len(records), by_kind={k: sum(r['kind'] == k for r in records) for k in sorted({r['kind'] for r in records})}, bytes=sum(Path(r['source']).stat().st_size for r in records)),
            held=st['held'], canonical_writes=False,
            notes=['New rows only; no existing index row, contract or asset changes. Rollback restores index.json and retention.json from the transaction backup and removes created files.',
                   'Mission-state GLBs have no asset.json descriptors; contracts pin them by sha256.'])
(P / 'plan.json').write_text(json.dumps(plan, indent=1) + '\n')
print(json.dumps(dict(records=len(records), by_kind=plan['counts']['by_kind'], bytes=plan['counts']['bytes'], skipped=len(skipped), plan_sha256=sha(P / 'plan.json'))))

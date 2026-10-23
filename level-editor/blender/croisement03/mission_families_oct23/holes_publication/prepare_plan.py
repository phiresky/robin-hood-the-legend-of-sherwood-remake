"""Prepare (NOT apply) the guarded LIBRARY publication of the Crossings03 leaf-covered hole mission states.

Approved scopes: round 1 (mission-families-oct23-v1/gallery/user-approval-oct23-v2.json, manifest 6ddbc783...): hole endpoint
appearance + the CROP_TO_MAP decision; round 2 (mission-families-oct23-v2/gallery/user-approval-oct23-v1.json, manifest
135ffcdf...): terrain cut v4 (watertight, coverage-limited caps, sealed wells) and the sealed-well colour.
Records, in order:
  1. native frame / profile resources   -> library/mission-states/croisement03/resources/ (identical existing files skipped)
  2. 2 endpoint models + the terrain receiver + apertures.json -> library/mission-states/croisement03/reviewed-holes-oct23-v1/
  3. 19 contracts (8 sites, 6 missions)  -> .../reviewed-holes-oct23-v1/contracts/
  4. retention bundle                   -> work/final/croisement03/holes-mission-states-oct23-v1/
  5. work/final/croisement03/retention.json (additive)
  6. library/mission-states/index.json  LAST: 19 new rows (with their aperture pin) appended; every existing row byte-identical.
Usage: python3 prepare_plan.py
"""
import hashlib, json
from pathlib import Path
P = Path(__file__).resolve().parent; W = P.parent; V1 = W.parent / 'mission-families-oct23-v1'; LE = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor'); LIB = LE / 'library'
REL = 'mission-states/croisement03/reviewed-holes-oct23-v1'; RES = 'mission-states/croisement03/resources'
BUNDLE_NAME = 'holes-mission-states-oct23-v1'; FINAL = LE / 'work/final/croisement03'; BUNDLE = FINAL / BUNDLE_NAME
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
def files(d, exclude=()):
    d = Path(d); return [p for p in sorted(d.rglob('*')) if p.is_file() and not any(x in p.relative_to(d).parts for x in exclude)]
APPROVAL = V1 / 'gallery/user-approval-oct23-v2.json'; appr = json.loads(APPROVAL.read_text())
assert appr['gallery_manifest_sha256'] == sha(V1 / 'gallery/manifest.json') == '6ddbc783da26053dd6566308064f0b76aebde18cb9425a5326230a5dee8f65d8'
assert any(c['id'] == 'c3-holes-endpoint-appearance' and c['decision'] == 'APPROVED' for c in appr['cards'])
assert any(d['id'] == 'tac17-off-map-frame' and d['decision'] == 'CROP_TO_MAP' for d in appr['decisions'])
APPROVAL2 = W / 'gallery/user-approval-oct23-v1.json'; appr2 = json.loads(APPROVAL2.read_text())
assert appr2['gallery_manifest_sha256'] == sha(W / 'gallery/manifest.json') == '135ffcdf8ddd641366e4a553593d5524d7059a6d3a86093d2a7ee65a7bdeed3e'
assert {'c3-holes-aperture-geometry-v4', 'c3-holes-sealed-well-appearance'} <= {c['id'] for c in appr2['cards'] if c['decision'] == 'APPROVED'}
man = json.loads((V1 / 'gallery/manifest.json').read_text()); man2 = json.loads((W / 'gallery/manifest.json').read_text())
for c in man['cards']:
    if c['id'] == 'c3-holes-endpoint-appearance':
        for m in c['models']: assert sha(m['path']) == m['sha256'], m['path']
for c in man2['cards']:
    if c['id'] == 'c3-holes-aperture-geometry-v4':
        for m in c['models']: assert sha(m['path']) == m['sha256'], m['path']
st = json.loads((P / 'stage/contracts.json').read_text()); rows_in = st['families']['holes']['index_rows_proposed']; assert len(rows_in) == 19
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
for ph in ('initial', 'applied'):
    assert sha(P / 'stage/library' / REL / ph / 'model.glb') == sha(V1 / 'holes/candidate-v1' / f'{ph}.glb') == sha(W / 'holes/candidate-v1' / f'{ph}.glb')
assert sha(P / 'stage/library' / REL / 'croisement03-terrain-apertures.glb') == sha(W / 'holes/aperture-v4/croisement03-terrain-apertures.glb') == sha(P / 'aperture-reproduction/croisement03-terrain-apertures.glb')
import shutil
for name, src in (('round1', V1 / 'tools'), ('round2', W / 'tools')):  # frozen snapshot: later lane edits cannot invalidate the plan
    d = P / 'stage/recipes' / name
    if not d.exists():
        d.mkdir(parents=True)
        for f in files(src, ('__pycache__',)): shutil.copyfile(f, d / f.name)
approvals = [APPROVAL, V1 / 'gallery/manifest.json', V1 / 'gallery/index.html', APPROVAL2, W / 'gallery/manifest.json', W / 'gallery/index.html']
c02 = LIB / 'mission-states/croisement02/reviewed-holes-v1'
prov = dict(status='PROVENANCE', derived_from=dict(
    initial=dict(path=str(c02 / 'initial/model.glb'), sha256=sha(c02 / 'initial/model.glb'), note='approved C02 hole initial; geometry bytes unchanged, observed texels -> C03 native'),
    applied=dict(path=str(c02 / 'applied/model.glb'), sha256=sha(c02 / 'applied/model.glb'), note='approved C02 hole applied; geometry bytes unchanged, observed texels -> C03 native'),
    receiver=dict(path=str(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'), sha256=sha(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'), note='installed C03 terrain; cut v4 reproduces byte-identically from hole_apertures_watertight.py')),
    native_profile='Croisement01 - hole (Trapcr03); identical masks/offsets/timing to Trapcr02', no_paid_generation=True)
(P / 'stage/provenance.json').write_text(json.dumps(prov, indent=1) + '\n')
groups = {
    'models': (W / 'holes/candidate-v1', files(W / 'holes/candidate-v1')),
    'models/retarget-reports': (V1 / 'holes/candidate-v1', [V1 / 'holes/candidate-v1/initial-retarget.json', V1 / 'holes/candidate-v1/applied-retarget.json']),
    'receiver': (W / 'holes/aperture-v4', files(W / 'holes/aperture-v4')),
    'receiver/reproduction': (P / 'aperture-reproduction', files(P / 'aperture-reproduction')),
    'editable-masters': (P / 'masters', [p for p in files(P / 'masters') if not p.name.endswith('-reexport.glb')]),
    'contracts-stage': (P / 'stage', [P / 'stage/contracts.json', P / 'stage/provenance.json']),
    'crops': (W / 'mounds-publication-v1/crops', files(W / 'mounds-publication-v1/crops')),
    'evidence/sites': (W, [W / 'holes/sites.json', W / 'analysis/site-dependencies.json', V1 / 'analysis/clearance-holes.json', V1 / 'analysis/palette-transfer.json', V1 / 'analysis/triggers.json',
                           V1 / 'analysis/blender-metric.txt', W / 'renders/holes-sites-v4/composites.json', W / 'analysis/watertight-v4.json', W / 'analysis/watertight-v3-rejected.json',
                           W / 'analysis/seethrough-v4.json', W / 'analysis/seethrough-v3.json', W / 'analysis/pit-section.json']),
    'evidence/sheets': (W / 'sheets', [V1 / 'sheets/hole-initial.png', V1 / 'sheets/hole-applied.png', W / 'sheets/hole-00-aperture-v4-context.png', W / 'sheets/hole-03-aperture-v4-context.png', W / 'sheets/hole-00-aperture-v4-closeups.png']),
    'evidence/scripts-decompiled': (V1 / 'scripts-decompiled', files(V1 / 'scripts-decompiled')),
    'approvals': (W, approvals),
    'recipes/round1': (P / 'stage/recipes/round1', files(P / 'stage/recipes/round1')),
    'recipes/round2': (P / 'stage/recipes/round2', files(P / 'stage/recipes/round2')),
    'recipes/publication': (P, [P / 'prepare_plan.py', P / 'execute_transaction.py', P / 'validate_installed.mjs']),
}
for prefix, (root, fs) in groups.items():
    for f in fs:
        assert f.is_file() and not f.is_symlink(), f
        rel = Path(prefix) / (f.parent.parent.name + '-' + f.name if prefix == 'approvals' else f.name if prefix in ('evidence/sites', 'evidence/sheets') else (f.relative_to(root) if f.is_relative_to(root) else f.name))
        rec(f, BUNDLE / rel, 'retention_bundle_file')
targets = [r['target'] for r in records]; assert len(set(targets)) == len(targets)
bundle_files = {str(Path(r['target']).relative_to(BUNDLE)): r['new_sha256'] for r in records if r['kind'] == 'retention_bundle_file'}
bm = dict(schema_version=1, map='croisement03', bundle=BUNDLE_NAME, status='HOLE_MISSION_STATES_PUBLICATION_RETENTION', library_dir=REL,
          contracts={r['id']: r['contract'] for r in rows_in}, approvals={str(a): sha(a) for a in approvals}, files=bundle_files,
          limitations=['All 8 hole sites / 19 instances.', 'No whole-map completion claim.'])
(P / 'stage/bundle-manifest.json').write_text(json.dumps(bm, indent=1) + '\n'); rec(P / 'stage/bundle-manifest.json', BUNDLE / 'retention.json', 'retention_bundle_manifest')
# additive final retention index
RT = FINAL / 'retention.json'; rt_old = sha(RT); rt = json.loads(RT.read_text()); prior_files = len(rt['files'])
rt['files'] = rt['files'] + [dict(path=f'{BUNDLE_NAME}/{k}', sha256=v, bytes=Path(next(r['source'] for r in records if r['target'] == str(BUNDLE / k))).stat().st_size, role='hole mission states') for k, v in sorted(bundle_files.items())] + \
              [dict(path=f'{BUNDLE_NAME}/retention.json', sha256=sha(P / 'stage/bundle-manifest.json'), bytes=(P / 'stage/bundle-manifest.json').stat().st_size, role='bundle manifest')]
rt['hole_mission_states_oct23_update'] = dict(status='INSTALLED_WITH_LIBRARY_TRANSACTION', parent_retention_sha256=rt_old, bundle=BUNDLE_NAME, added_mission_states=len(rows_in),
                                               added_files=len(rt['files']) - prior_files, prior_file_records_preserved=prior_files, prior_assets_preserved=len(rt['assets']))
(P / 'stage/final-retention.json').write_text(json.dumps(rt, indent=1) + '\n'); rec(P / 'stage/final-retention.json', RT, 'final_retention_index', old=rt_old)
# index LAST
INDEX = LIB / 'mission-states/index.json'; raw = INDEX.read_bytes(); idx = json.loads(raw)
assert (json.dumps(idx, indent=1) + '\n').encode() == raw or (json.dumps(idx, indent=2) + '\n').encode() == raw, 'index formatting not reproducible'
indent = 1 if (json.dumps(idx, indent=1) + '\n').encode() == raw else 2
existing = {e['id'] for e in idx['entries']}; added = []
for r in rows_in:
    assert r['id'] not in existing
    e = dict(id=r['id'], name=f"Crossings03 leaf-covered hole — {r['site']} ({r['mission']})", kind='transition', map='Croisement03', mission=r['mission'],
             contract=r['contract'], mission_data=r['mission_data'], level_data=r['level_data'], aperture=r['aperture'])
    for k in ('mission_data', 'level_data'): assert sha(LIB / e[k]['path']) == e[k]['sha256']
    idx['entries'].append(e); added.append(r['id'])
(P / 'stage/index.json').write_text(json.dumps(idx, indent=indent) + '\n')
assert json.loads((P / 'stage/index.json').read_text())['entries'][:len(json.loads(raw)['entries'])] == json.loads(raw)['entries']
rec(P / 'stage/index.json', INDEX, 'mission_state_index', old=sha(INDEX))
protected = {str(LIB / 'scenes/croisement03.rhlos-map.json'): sha(LIB / 'scenes/croisement03.rhlos-map.json'),
             str(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'): sha(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'),
             str(c02 / 'initial/model.glb'): sha(c02 / 'initial/model.glb'), str(c02 / 'applied/model.glb'): sha(c02 / 'applied/model.glb'),
             str(LIB / '3d-assets/croisement03/croisement03-terrain/asset.json'): sha(LIB / '3d-assets/croisement03/croisement03-terrain/asset.json')}
for r in rows_in:
    for k in ('mission_data', 'level_data'): protected[str(LIB / r[k]['path'])] = r[k]['sha256']
plan = dict(status='PREPARED_NOT_APPLIED', map='croisement03', family='Croisement01 - hole (leaf-covered holes)', library=str(LIB),
            library_dirs=[str(LIB / REL), str(LIB / RES)], final_bundle=str(BUNDLE), final_retention=str(RT), records=records, index_last=True,
            index_rows_added=added, resources_already_present_identical=skipped, live_index_sha256_at_prepare=sha(INDEX), protected=protected,
            proofs=[dict(path=str(a), sha256=sha(a)) for a in approvals],
            counts=dict(records=len(records), by_kind={k: sum(r['kind'] == k for r in records) for k in sorted({r['kind'] for r in records})}, bytes=sum(Path(r['source']).stat().st_size for r in records)),
            held=st['held'], canonical_writes=False,
            notes=['New rows only; no existing index row, contract or asset changes. Rollback restores index.json and retention.json from the transaction backup and removes created files.',
                   'Mission-state GLBs have no asset.json descriptors; contracts pin them by sha256.'])
(P / 'plan.json').write_text(json.dumps(plan, indent=1) + '\n')
print(json.dumps(dict(records=len(records), by_kind=plan['counts']['by_kind'], bytes=plan['counts']['bytes'], skipped=len(skipped), plan_sha256=sha(P / 'plan.json'))))

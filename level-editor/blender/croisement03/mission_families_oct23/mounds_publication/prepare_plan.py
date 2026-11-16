"""Prepare (NOT apply) the guarded LIBRARY publication of the Crossings03 hiding-mound mission states.

Approved scopes (receipt mission-families-oct23-v1/gallery/user-approval-oct23-v2.json, manifest 6ddbc783...): mound
endpoint appearance, placement at 21 sites, runtime contracts; plus the CROP_TO_MAP decision for the 4 Tac17 off-map frames.
Records, in order:
  1. native frame / profile resources   -> library/mission-states/croisement03/resources/  (content addressed; existing
                                            identical files are skipped, a differing existing file aborts)
  2. 2 models                           -> library/mission-states/croisement03/reviewed-mounds-oct23-v1/{initial,applied}/model.glb
  3. 23 contracts (19 approved + 4 Tac17 after the approved crop) -> .../reviewed-mounds-oct23-v1/contracts/
  4. retention bundle                   -> work/final/croisement03/mounds-mission-states-oct23-v1/
  5. work/final/croisement03/retention.json (additive: + bundle files, + update note; every prior record preserved)
  6. library/mission-states/index.json  LAST: 23 new rows appended; every existing row byte-identical.
Usage: python3 prepare_plan.py
"""
import hashlib, json
from pathlib import Path
P = Path(__file__).resolve().parent; W = P.parent; V1 = W.parent / 'mission-families-oct23-v1'; LE = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor'); LIB = LE / 'library'
REL = 'mission-states/croisement03/reviewed-mounds-oct23-v1'; RES = 'mission-states/croisement03/resources'
BUNDLE_NAME = 'mounds-mission-states-oct23-v1'; FINAL = LE / 'work/final/croisement03'; BUNDLE = FINAL / BUNDLE_NAME
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
def files(d, exclude=()):
    d = Path(d); return [p for p in sorted(d.rglob('*')) if p.is_file() and not any(x in p.relative_to(d).parts for x in exclude)]
APPROVAL = V1 / 'gallery/user-approval-oct23-v2.json'; appr = json.loads(APPROVAL.read_text())
assert appr['gallery_manifest_sha256'] == sha(V1 / 'gallery/manifest.json') == '6ddbc783da26053dd6566308064f0b76aebde18cb9425a5326230a5dee8f65d8'
ok = {c['id'] for c in appr['cards'] if c['decision'] == 'APPROVED'}
assert {'c3-mounds-endpoint-appearance', 'c3-mounds-site-placement-geometry', 'c3-mounds-runtime-contracts'} <= ok
assert any(d['id'] == 'tac17-off-map-frame' and d['decision'] == 'CROP_TO_MAP' for d in appr['decisions'])
man = json.loads((V1 / 'gallery/manifest.json').read_text())
for c in man['cards']:
    if c['id'].startswith('c3-mounds'):
        for m in c.get('models', []): assert sha(m['path']) == m['sha256'], m['path']  # approved bytes unchanged
st = json.loads((P / 'stage/contracts.json').read_text()); rows_in = st['families']['mounds']['index_rows_proposed']; assert len(rows_in) == 23
approved_contracts = {e['path'].split('/contracts/')[1] for c in man['cards'] if c['id'] == 'c3-mounds-runtime-contracts' for e in c['evidence'] if '/contracts/' in e['path']}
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
        assert rel.startswith(REL + '/') and not t.exists(), rel; rec(src, t, 'library_mission_state_model')
for r in rows_in:
    rel = r['contract']['path']; src = P / 'stage/library' / rel; assert sha(src) == r['contract']['sha256'] and not (LIB / rel).exists()
    rec(src, LIB / rel, 'library_mission_state_contract')
# models are the approved bytes
for ph in ('initial', 'applied'):
    assert sha(P / 'stage/library' / REL / ph / 'model.glb') == sha(V1 / 'mounds/candidate-v1' / f'{ph}.glb')
import shutil
for name, src in (('round1', V1 / 'tools'), ('round2', W / 'tools')):  # frozen snapshot: later lane edits cannot invalidate the plan
    d = P / 'stage/recipes' / name
    if not d.exists():
        d.mkdir(parents=True)
        for f in files(src, ('__pycache__',)): shutil.copyfile(f, d / f.name)
approvals = [APPROVAL, V1 / 'gallery/manifest.json', V1 / 'gallery/index.html']
c02 = LIB / 'mission-states/croisement02/reviewed-mounds-v1'
prov = dict(status='PROVENANCE', derived_from=dict(
    initial=dict(path=str(c02 / 'site-02/model.glb'), sha256=sha(c02 / 'site-02/model.glb'), note='approved C02 flat-ground mound site-02 model; geometry/UV/index bytes unchanged, root translation to sprite-relative, observed texels -> C03 native'),
    applied=dict(path=str(c02 / 'scatter.glb'), sha256=sha(c02 / 'scatter.glb'), note='approved C02 scatter-site-02 receiver quad; texture -> C03 last transition frame')),
    native_profile='Croisement01 - hiding Pc (Trapcr03); identical masks/offsets/timing to Trapcr02', no_paid_generation=True)
(P / 'stage/provenance.json').write_text(json.dumps(prov, indent=1) + '\n')
groups = {
    'models': (V1 / 'mounds/candidate-v1', files(V1 / 'mounds/candidate-v1')),
    'editable-masters': (P / 'masters', [p for p in files(P / 'masters') if not p.name.endswith('-reexport.glb')]),
    'contracts-stage': (P / 'stage', [P / 'stage/contracts.json', P / 'stage/provenance.json']),
    'crops': (P / 'crops', files(P / 'crops')),
    'evidence/sites': (V1, [V1 / 'mounds/sites.json', V1 / 'analysis/site-dependencies.json', V1 / 'analysis/clearance-mounds.json', V1 / 'analysis/palette-transfer.json',
                            V1 / 'analysis/triggers.json', V1 / 'analysis/blender-metric.txt', V1 / 'renders/mounds-sites-v1/composites.json']),
    'evidence/sheets': (V1 / 'sheets', [V1 / 'sheets' / n for n in ('mound-initial.png', 'mound-applied.png', 'mound-sites-candidates.png', 'mound-sites-held.png')]),
    'evidence/scripts-decompiled': (V1 / 'scripts-decompiled', files(V1 / 'scripts-decompiled')),
    'approvals': (V1 / 'gallery', approvals),
    'recipes/round1': (P / 'stage/recipes/round1', files(P / 'stage/recipes/round1')),
    'recipes/round2': (P / 'stage/recipes/round2', files(P / 'stage/recipes/round2')),
    'recipes/publication': (P, [P / 'prepare_plan.py', P / 'execute_transaction.py', P / 'validate_installed.mjs']),
}
for prefix, (root, fs) in groups.items():
    for f in fs:
        assert f.is_file() and not f.is_symlink(), f
        rel = Path(prefix) / (f.relative_to(root) if f.is_relative_to(root) else f.name)
        rec(f, BUNDLE / rel, 'retention_bundle_file')
targets = [r['target'] for r in records]; assert len(set(targets)) == len(targets)
bundle_files = {str(Path(r['target']).relative_to(BUNDLE)): r['new_sha256'] for r in records if r['kind'] == 'retention_bundle_file'}
bm = dict(schema_version=1, map='croisement03', bundle=BUNDLE_NAME, status='MOUND_MISSION_STATES_PUBLICATION_RETENTION', library_dir=REL,
          contracts={r['id']: r['contract'] for r in rows_in}, approvals={str(a): sha(a) for a in approvals}, files=bundle_files,
          limitations=['4 mound sites held (contact/bank/trees); holes held pending the aperture fix.', 'No whole-map completion claim.'])
(P / 'stage/bundle-manifest.json').write_text(json.dumps(bm, indent=1) + '\n'); rec(P / 'stage/bundle-manifest.json', BUNDLE / 'retention.json', 'retention_bundle_manifest')
# additive final retention index
RT = FINAL / 'retention.json'; rt_old = sha(RT); rt = json.loads(RT.read_text()); prior_files = len(rt['files'])
rt['files'] = rt['files'] + [dict(path=f'{BUNDLE_NAME}/{k}', sha256=v, bytes=Path(next(r['source'] for r in records if r['target'] == str(BUNDLE / k))).stat().st_size, role='mound mission states') for k, v in sorted(bundle_files.items())] + \
              [dict(path=f'{BUNDLE_NAME}/retention.json', sha256=sha(P / 'stage/bundle-manifest.json'), bytes=(P / 'stage/bundle-manifest.json').stat().st_size, role='bundle manifest')]
rt['mound_mission_states_oct23_update'] = dict(status='INSTALLED_WITH_LIBRARY_TRANSACTION', parent_retention_sha256=rt_old, bundle=BUNDLE_NAME, added_mission_states=len(rows_in),
                                               added_files=len(rt['files']) - prior_files, prior_file_records_preserved=prior_files, prior_assets_preserved=len(rt['assets']))
(P / 'stage/final-retention.json').write_text(json.dumps(rt, indent=1) + '\n'); rec(P / 'stage/final-retention.json', RT, 'final_retention_index', old=rt_old)
# index LAST
INDEX = LIB / 'mission-states/index.json'; raw = INDEX.read_bytes(); idx = json.loads(raw)
assert (json.dumps(idx, indent=1) + '\n').encode() == raw or (json.dumps(idx, indent=2) + '\n').encode() == raw, 'index formatting not reproducible'
indent = 1 if (json.dumps(idx, indent=1) + '\n').encode() == raw else 2
existing = {e['id'] for e in idx['entries']}; added = []
sites = {s['id']: s for s in json.loads((V1 / 'mounds/sites.json').read_text())['sites']}
for r in rows_in:
    assert r['id'] not in existing
    e = dict(id=r['id'], name=f"Crossings03 hiding mound — {r['site']} ({r['mission']})", kind='transition', map='Croisement03', mission=r['mission'],
             contract=r['contract'], mission_data=r['mission_data'], level_data=r['level_data'])
    for k in ('mission_data', 'level_data'): assert sha(LIB / e[k]['path']) == e[k]['sha256']
    idx['entries'].append(e); added.append(r['id'])
(P / 'stage/index.json').write_text(json.dumps(idx, indent=indent) + '\n')
assert json.loads((P / 'stage/index.json').read_text())['entries'][:len(json.loads(raw)['entries'])] == json.loads(raw)['entries']
rec(P / 'stage/index.json', INDEX, 'mission_state_index', old=sha(INDEX))
protected = {str(LIB / 'scenes/croisement03.rhlos-map.json'): sha(LIB / 'scenes/croisement03.rhlos-map.json'),
             str(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'): sha(LIB / '3d-assets/croisement03/croisement03-terrain/model.glb'),
             str(c02 / 'site-02/model.glb'): sha(c02 / 'site-02/model.glb'), str(c02 / 'scatter.glb'): sha(c02 / 'scatter.glb')}
for r in rows_in:
    for k in ('mission_data', 'level_data'): protected[str(LIB / r[k]['path'])] = r[k]['sha256']
plan = dict(status='PREPARED_NOT_APPLIED', map='croisement03', family='Croisement01 - hiding Pc (hiding mounds)', library=str(LIB),
            library_dirs=[str(LIB / REL), str(LIB / RES)], final_bundle=str(BUNDLE), final_retention=str(RT), records=records, index_last=True,
            index_rows_added=added, resources_already_present_identical=skipped, live_index_sha256_at_prepare=sha(INDEX), protected=protected,
            proofs=[dict(path=str(a), sha256=sha(a)) for a in approvals],
            counts=dict(records=len(records), by_kind={k: sum(r['kind'] == k for r in records) for k in sorted({r['kind'] for r in records})}, bytes=sum(Path(r['source']).stat().st_size for r in records)),
            held=st['held'], canonical_writes=False,
            notes=['New rows only; no existing index row, contract or asset changes. Rollback restores index.json and retention.json from the transaction backup and removes created files.',
                   'Mission-state GLBs have no asset.json descriptors; contracts pin them by sha256.'])
(P / 'plan.json').write_text(json.dumps(plan, indent=1) + '\n')
print(json.dumps(dict(records=len(records), by_kind=plan['counts']['by_kind'], bytes=plan['counts']['bytes'], skipped=len(skipped), plan_sha256=sha(P / 'plan.json'))))

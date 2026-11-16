"""Prepare (never apply) the guarded library publication of the 7 approved native canopy bindings.

python3 -I prepare.py      (writes only inside this directory; refuses an existing stage)
Approval: trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json, option A for
croisement03-native-arbre01/02/03/04/07/08/09 (exact native frames, Arbre06 precedent).
Inputs: ../wind/scenery-library (tools/stage_wind.mjs; Arbre06 control reproduced the installed bytes).
Records (all creates except the last three): retention bundle files, bundle manifest, retention
manifest (replace), 7 x {asset.json, model.glb}, scenery resource directories, scene (replace: +7
assetSources, +7 placements, nothing else), index (replace LAST: +7 rows, all 1294+ live rows
byte-identical). Rebased on the LIVE index/scene/retention at prepare time; the executor refuses
any drift (re-run prepare in a new version directory).
"""
from pathlib import Path
import copy, hashlib, json, shutil, sys

W = Path(__file__).resolve().parent
V2 = W.parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
LE = ROOT / 'level-editor'; LIB = LE / 'library'
sys.path.insert(0, str(LE / 'refinement'))
from asset_index import discover_asset_index, encoded, validate_asset_index
STAGED = V2 / 'wind/scenery-library'
APPROVAL = V2.parent / 'trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json'
APPROVAL_SHA = 'c9adaa04c4275c86a4af08473e2aa488800574bc1237717531b48ff1fe8702aa'
IDS = [f'croisement03-native-arbre{n}' for n in ('01', '02', '03', '04', '07', '08', '09')]
FINAL = LE / 'work/final/croisement03'; FINAL_MANIFEST = FINAL / 'retention.json'
BUNDLE_NAME = 'native-canopy-bindings-oct23-v1'; FINAL_BUNDLE = FINAL / BUNDLE_NAME
STAGE = W / 'stage'; BUNDLE = W / 'bundle' / BUNDLE_NAME; OUT = W / 'root-transaction-oct23-v1'
MAP = LIB / 'scenes/croisement03.rhlos-map.json'; INDEX = LIB / '3d-assets/index.json'


def sha(p):
    p = Path(p)
    if not p.exists(): return None
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def require(ok, msg):
    if not ok: raise SystemExit('REFUSED: ' + msg)


def dump(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(data, indent=2) + '\n')


def main():
    require(not STAGE.exists() and not OUT.exists() and not (W / 'bundle').exists(), 'Already prepared; new version dir required')
    require(sha(APPROVAL) == APPROVAL_SHA, 'Approval receipt drift')
    approval = json.loads(APPROVAL.read_text())
    for aid in IDS:
        card = next(c for c in approval['cards'] if c['id'] == aid + '-wind-binding')
        require(card['decision'] == 'APPROVED' and card['option'] == 'A', 'Card ' + aid)
    contract = json.loads((V2 / 'wind/animation-contract.json').read_text())
    require(contract['control_arbre06']['reproduces_installed'] and contract['approval_sha256'] == APPROVAL_SHA, 'Wind contract')
    staged = json.loads((STAGED / 'scenery-animation-assets.json').read_text())
    require(sorted(r['id'] for r in staged['assetSources']) == IDS, 'Staged asset set')
    # ---- staged library payload (creates only)
    payload = []
    for aid in IDS:
        for name in ('asset.json', 'model.glb', 'lossy.glb', 'lossy.glb.receipt.json'):
            rel = f'3d-assets/{aid}/{name}'; payload.append(rel)
        res_dir = STAGED / f'scenery/{aid}.rhs.d'
        payload += [p.relative_to(STAGED).as_posix() for p in sorted(res_dir.rglob('*')) if p.is_file()]
    for rel in payload:
        require((STAGED / rel).is_file() and not (LIB / rel).exists(), 'Payload collision or missing: ' + rel)
    for aid in IDS:
        require(not (LIB / '3d-assets' / aid).exists() and not (LIB / f'scenery/{aid}.rhs.d').exists(), 'Library already has ' + aid)
    for ref in staged['assetSources']:
        require(sha(STAGED / ref['descriptor']) == ref['descriptor_sha256'] and sha(STAGED / ref['model']) == ref['model_sha256'], 'Staged pins ' + ref['id'])
        for r in ref['resources']: require(sha(STAGED / r['path']) == r['sha256'], 'Staged resource ' + r['path'])
    # ---- scene: +7 refs, +7 placements (live rebased)
    map_bytes = MAP.read_bytes(); scene = json.loads(map_bytes); before = copy.deepcopy(scene)
    require(not any(r['id'] in IDS for r in scene['assetSources']) and not any(set(p['assets']) & set(IDS) for p in scene['placements']), 'Scene already binds')
    objects = {o['id']: o for o in staged['objects']}
    for ref in sorted(staged['assetSources'], key=lambda r: r['id']):
        scene['assetSources'].append(ref)
        t = objects[ref['id']]['transform']
        # idMode 'group': part id '<placement>:scenery-animation' (every scenery-animation asset shares node 'scenery-animation';
        # the installed Arbre06 already owns the bare id). Clock correspondence matches compiled animations, not ids.
        scene['placements'].append({'id': ref['id'], 'transform': {k: t[k] for k in ('dx', 'dy', 'dz', 'rot_deg')}, 'assets': [ref['id']], 'idMode': 'group'})
    require({k: v for k, v in scene.items() if k not in ('assetSources', 'placements')} == {k: v for k, v in before.items() if k not in ('assetSources', 'placements')}, 'Scene other fields changed')
    require(scene['assetSources'][:len(before['assetSources'])] == before['assetSources'] and scene['placements'][:len(before['placements'])] == before['placements'], 'Prior scene rows changed')
    indent = 2 if map_bytes.startswith(b'{\n  ') else None
    STAGE.mkdir(parents=True)
    stage_map = STAGE / 'croisement03.rhlos-map.json'
    stage_map.write_bytes((json.dumps(scene, indent=indent) + '\n').encode() if indent else (json.dumps(scene) + '\n').encode())
    # serialization check: re-encoding the live scene with the same rule reproduces it byte-for-byte
    require(((json.dumps(before, indent=indent) + '\n').encode() if indent else (json.dumps(before) + '\n').encode()) == map_bytes, 'Live scene encoding not reproducible')
    # ---- index: +7 rows (LAST), every live row byte-identical
    index_bytes = INDEX.read_bytes(); live = json.loads(index_bytes)
    require(encoded(live) == index_bytes, 'Live index encoding not reproducible')
    rows = discover_asset_index(STAGED / '3d-assets', descriptors=[f'{aid}/asset.json' for aid in IDS])['assets']
    require(sorted(r['id'] for r in rows) == IDS and not any(a['id'] in IDS for a in live['assets']), 'Index rows')
    merged = {'version': live['version'], 'assets': sorted(live['assets'] + rows, key=lambda e: e['id'])}
    files = {f'{aid}/{n}': STAGED / '3d-assets' / aid / n for aid in IDS for n in ('asset.json', 'model.glb', 'lossy.glb', 'lossy.glb.receipt.json')}
    validate_asset_index(LIB / '3d-assets', merged, files=files)
    stage_index = STAGE / 'index.json'; stage_index.write_bytes(encoded(merged))
    kept = [a for a in merged['assets'] if a['id'] not in IDS]
    require([json.dumps(a, sort_keys=True) for a in kept] == [json.dumps(a, sort_keys=True) for a in live['assets']], 'Live index rows changed')
    dump(W / 'index-preservation.json', dict(live_index_sha256=sha(INDEX), live_rows=len(live['assets']), added_rows=IDS, merged_rows=len(merged['assets']),
                                            all_live_rows_identical=True, staged_index_sha256=sha(stage_index)))
    dump(W / 'scene-preservation.json', dict(live_scene_sha256=sha(MAP), added_asset_sources=IDS, added_placements=IDS, other_fields_identical=True,
                                            prior_rows_identical=True, staged_scene_sha256=sha(stage_map)))
    # ---- retention bundle
    retained = [(APPROVAL, 'user approval receipt (option A)'), (V2.parent / 'trees-completion-oct22-v1/gallery/manifest.json', 'approved gallery manifest'),
                (V2 / 'wind/animation-contract.json', 'native round-trip + Arbre06 control contract'), (V2 / 'tools/stage_wind.mjs', 'staging recipe'),
                (W / 'prepare.py', 'preparation recipe'), (W / 'execute_transaction.py', 'executor'),
                (LE / 'work/active/croisement03/baseline/Croisement03.rhp.json', 'native level source')]
    for p in sorted((STAGED).rglob('*')):
        if p.is_file(): retained.append((p, 'staged scenery library (exact native frames)'))
    files_out = []; seen = set()
    for src, role in retained:
        rel = 'bundle/' + Path(src).relative_to(ROOT).as_posix()
        if rel in seen: continue
        seen.add(rel); dst = BUNDLE / rel; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst)
        require(sha(dst) == sha(src), 'copy ' + str(src)); files_out.append(dict(path=rel, sha256=sha(dst), bytes=dst.stat().st_size, role=role, source=str(src)))
    for name in ('index-preservation.json', 'scene-preservation.json'):
        dst = BUNDLE / 'publication' / name; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(W / name, dst)
        files_out.append(dict(path='publication/' + name, sha256=sha(dst), bytes=dst.stat().st_size, role='preservation proof', source=str(W / name)))
    new_assets = [dict(asset_id=r['id'], published_library_entry=f'level-editor/library/{r["model"]}', published_sha256=r['model_sha256'],
                       published_descriptor_sha256=r['descriptor_sha256'], resources=len(r['resources']),
                       approvals={'wind': {'receipt': f'{BUNDLE_NAME}/bundle/' + APPROVAL.relative_to(ROOT).as_posix(), 'card_id': r['id'] + '-wind-binding', 'option': 'A'}},
                       appearance_states='Exact native source frames (no synthesis)', whole_map_complete=False) for r in staged['assetSources']]
    bundle_manifest = dict(schema_version=1, map='croisement03', bundle=BUNDLE_NAME, status='PREPARED_NATIVE_CANOPY_BINDINGS_BUNDLE', assets=new_assets,
                           files=[{k: v for k, v in f.items() if k != 'source'} for f in files_out])
    bundle_retention = W / 'bundle-retention-final.json'; dump(bundle_retention, bundle_manifest)
    prior_bytes = FINAL_MANIFEST.read_bytes(); prior = json.loads(prior_bytes)
    require(json.dumps(prior, indent=2).encode() + b'\n' == prior_bytes, 'Prior retention serialization')
    require(not any(a['asset_id'] in IDS for a in prior['assets']) and not FINAL_BUNDLE.exists(), 'Already retained')
    updated = copy.deepcopy(prior); updated['assets'] = prior['assets'] + new_assets
    added = [dict(path=f'{BUNDLE_NAME}/{f["path"]}', sha256=f['sha256'], bytes=f['bytes'], role=f['role']) for f in files_out]
    added.append(dict(path=f'{BUNDLE_NAME}/retention.json', sha256=sha(bundle_retention), bytes=bundle_retention.stat().st_size, role='bundle manifest'))
    updated['files'] = prior['files'] + added
    updated['native_canopy_bindings_oct23_update'] = dict(status='PREPARED_ROOT_TRANSACTION_PENDING', parent_retention_sha256=sha(FINAL_MANIFEST), bundle=BUNDLE_NAME,
        added_assets=IDS, added_files=len(added), prior_assets_preserved=len(prior['assets']), prior_file_records_preserved=len(prior['files']),
        limitations=['Exact native frames; automatic scenery clock binds by the existing runtime rule (acceptance packet pending).', 'No whole-map completion claim.'])
    final_manifest = W / 'final-retention.json'; dump(final_manifest, updated)
    # ---- records
    records = [dict(source=str(BUNDLE / f['path']), target=str(FINAL_BUNDLE / f['path']), old_sha256=None, new_sha256=f['sha256'], operation='create', kind='retention_bundle_file') for f in files_out]
    records.append(dict(source=str(bundle_retention), target=str(FINAL_BUNDLE / 'retention.json'), old_sha256=None, new_sha256=sha(bundle_retention), operation='create', kind='retention_bundle_manifest'))
    records.append(dict(source=str(final_manifest), target=str(FINAL_MANIFEST), old_sha256=sha(FINAL_MANIFEST), new_sha256=sha(final_manifest), operation='replace', kind='retention_manifest'))
    for rel in payload:
        kind = 'library_scenery_resource' if rel.startswith('scenery/') else 'library_' + Path(rel).name.replace('.', '_')
        records.append(dict(source=str(STAGED / rel), target=str(LIB / rel), old_sha256=None, new_sha256=sha(STAGED / rel), operation='create', kind=kind))
    records.append(dict(source=str(stage_map), target=str(MAP), old_sha256=sha(MAP), new_sha256=sha(stage_map), operation='replace', kind='scene'))
    records.append(dict(source=str(stage_index), target=str(INDEX), old_sha256=sha(INDEX), new_sha256=sha(stage_index), operation='replace', kind='asset_index'))
    require(len({r['target'] for r in records}) == len(records) and records[-1]['target'] == str(INDEX), 'Index must be last / no duplicates')
    protected = {}
    for ref in before['assetSources']:
        for key in ('model', 'descriptor'):
            if key in ref:
                require(sha(LIB / ref[key]) == ref[key + '_sha256'], 'Live pin drift ' + ref[key]); protected[str(LIB / ref[key])] = ref[key + '_sha256']
    counts = {}
    for r in records: counts[r['kind']] = counts.get(r['kind'], 0) + 1
    budget = sum(Path(r['source']).stat().st_size + (Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in records)
    plan = dict(status='PREPARED_NOT_APPLIED', map='croisement03', asset_ids=IDS,
                scope='Publish the 7 approved native canopy bindings (exact native frames) as new scenery-animation assets with their resource directories, add only their 7 scene refs + placements and 7 index rows (index LAST), and retain approvals/contract/recipes additively.',
                library=str(LIB), final_bundle=str(FINAL_BUNDLE), final_manifest=str(FINAL_MANIFEST), records=records, protected=protected,
                proofs=[dict(path=str(p), sha256=sha(p)) for p in [APPROVAL, V2 / 'wind/animation-contract.json', W / 'index-preservation.json', W / 'scene-preservation.json']],
                counts=dict(records=len(records), by_kind=counts, retained_prior_assets=len(prior['assets']), retained_prior_file_records=len(prior['files'])),
                budget=dict(backup_and_incoming_bytes=budget, reserve_bytes=10 * 1024**3, required_free_bytes=budget + 10 * 1024**3),
                index_last=True, canonical_writes=False, browser_packet=str(W / 'browser-packet-v1'),
                limitations=['Per-file atomicity; quiescent readers required.', 'New bindings include the authoring pipeline lossy.glb + receipt (installed Arbre06 predates lossy derivatives and has none).', 'Live index/scene/retention pinned whole-file: any drift -> re-prepare (rebase).'])
    # ---- private strict validation on a symlink overlay (live library + staged new files)
    import os, subprocess
    (W / 'baseline').mkdir(); shutil.copyfile(MAP, W / 'baseline/croisement03.rhlos-map.json'); require(sha(W / 'baseline/croisement03.rhlos-map.json') == sha(MAP), 'baseline copy')
    os.symlink(LIB, W / 'baseline-library')
    P = W / 'private-library'; P.mkdir()
    for item in LIB.iterdir():
        if item.name not in ('3d-assets', 'scenes', 'scenery'): os.symlink(item, P / item.name)
    for sub in ('3d-assets', 'scenes', 'scenery'):
        (P / sub).mkdir()
        for item in (LIB / sub).iterdir():
            if not (sub == '3d-assets' and item.name == 'index.json') and not (sub == 'scenes' and item.name == 'croisement03.rhlos-map.json'):
                os.symlink(item, P / sub / item.name)
    for aid in IDS:
        os.symlink(STAGED / '3d-assets' / aid, P / '3d-assets' / aid); os.symlink(STAGED / f'scenery/{aid}.rhs.d', P / f'scenery/{aid}.rhs.d')
    os.symlink(stage_index, P / '3d-assets/index.json'); os.symlink(stage_map, P / 'scenes/croisement03.rhlos-map.json')
    subprocess.run(['prlimit', '--as=8589934592', 'node', '--max-old-space-size=4096', str(W / 'validate.mjs'), str(stage_map), str(P), str(W / 'baseline/croisement03.rhlos-map.json'),
                    str(W / 'baseline-library'), str(W / 'private-validation.json')], cwd=LE, check=True)
    require(json.loads((W / 'private-validation.json').read_text())['gameplay_identical_to_live'], 'Private validation')
    plan['proofs'].append(dict(path=str(W / 'private-validation.json'), sha256=sha(W / 'private-validation.json')))
    OUT.mkdir(); dump(OUT / 'plan.json', plan)
    dump(OUT / 'executor-pins.json', {str(W / n): sha(W / n) for n in ['prepare.py', 'execute_transaction.py', 'core/transaction.py', 'core/restart44_static_transaction.py']})
    print(json.dumps(dict(status='PLAN_WRITTEN', plan_sha256=sha(OUT / 'plan.json'), records=len(records), by_kind=counts)))


if __name__ == '__main__':
    main()

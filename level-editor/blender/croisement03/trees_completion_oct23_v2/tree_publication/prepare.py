"""Prepare (never apply) the guarded library publication of the 8 approved Tree02-09 wood assets.

python3 -I prepare.py [VERSION]   e.g. v2 (default v1). Writes stage-VERSION, bundle-VERSION, root-transaction-oct23-VERSION and
VERSION-suffixed proofs/overlays only inside this directory; refuses existing outputs. v2 = rebase onto the live retention
manifest after the mounds publication (every prior record kept).
Approvals: geometry restart2/approved-hub-v17-v23-plus-two-v1 (ca25ba93), fill inputs + wind + crown policy W +
owner mapping trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json (c9adaa04), appearance
gallery/user-approval-oct23-v2.json (binds gallery manifest abe68969).
Inputs: ../integration/stage-v3 (layered export_editor models per the trio recipe + parity-v3 descriptors),
rebased on the LIVE map that already contains the installed native canopy bindings.
Records: retention bundle files, bundle manifest, retention manifest (replace), 8 x {asset.json, model.glb}
(creates under 3d-assets/croisement03/), scene (replace: 13 baseline groups' refs + placements removed, 8 tree
refs + placements added, group 012 and everything else untouched), index (replace LAST: +8 rows; all live rows,
including the 13 retired groups' palette rows, byte-identical; no library file is deleted - trio precedent).
"""
from pathlib import Path
import copy, hashlib, json, os, shutil, subprocess, sys

W = Path(__file__).resolve().parent; V2 = W.parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
LE = ROOT / 'level-editor'; LIB = LE / 'library'; R2 = LE / 'work/active/croisement03/restart2'
sys.path.insert(0, str(LE / 'refinement'))
from asset_index import discover_asset_index, encoded, validate_asset_index
STAGE_IN = V2 / 'integration/stage-v3'; PAR = V2 / 'integration/parity-v3'
IDS = [f'croisement03-tree-{t:02}' for t in range(2, 10)]
APPROVALS = {V2.parent / 'trees-completion-oct22-v1/gallery/user-approval-oct23-v1.json': 'c9adaa04c4275c86a4af08473e2aa488800574bc1237717531b48ff1fe8702aa',
             V2 / 'gallery/user-approval-oct23-v2.json': '1865705b6d5bc844ff88e9231cd1f0c47b7ac536207bc0136c00e4ce9c360c4b',
             R2 / 'approved-hub-v17-v23-plus-two-v1/user-approval.json': 'ca25ba9362b26dfb8ac1239f7acd7b56929463498b125bed0f42dcd98ec628f4'}
FINAL = LE / 'work/final/croisement03'; FINAL_MANIFEST = FINAL / 'retention.json'
BUNDLE_NAME = 'trees02-09-oct23-v1'; FINAL_BUNDLE = FINAL / BUNDLE_NAME
VERSION = sys.argv[1] if len(sys.argv) > 1 else 'v1'; SFX = '' if VERSION == 'v1' else '-' + VERSION
STAGE = W / ('stage' + SFX); BUNDLE = W / ('bundle' + SFX) / BUNDLE_NAME; OUT = W / f'root-transaction-oct23-{VERSION}'
MAP = LIB / 'scenes/croisement03.rhlos-map.json'; INDEX = LIB / '3d-assets/index.json'
SKIP_DIRS = {'baked-projection-v1/actual', 'renders-tmp'}


def sha(p):
    p = Path(p)
    if not p.exists(): return None
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()


def require(ok, msg):
    if not ok: raise SystemExit('REFUSED: ' + msg)


def dump(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(data, indent=2) + '\n')


def main():
    require(not STAGE.exists() and not OUT.exists() and not BUNDLE.parent.exists(), 'Already prepared; new version dir required')
    for p, h in APPROVALS.items(): require(sha(p) == h, 'Approval drift ' + str(p))
    a1 = json.loads(list(APPROVALS)[0].read_text()); a2 = json.loads(list(APPROVALS)[1].read_text())
    require(a2['gallery_manifest_sha256'] == sha(V2 / 'gallery/manifest.json'), 'Appearance receipt binds another gallery')
    gallery = json.loads((V2 / 'gallery/manifest.json').read_text())
    for t in range(2, 10):
        require(next(c for c in a1['cards'] if c['id'] == f'croisement03-tree{t:02}-wood-fill-input')['decision'] == 'APPROVED', 'fill input')
        require(next(c for c in a2['cards'] if c['id'] == f'croisement03-tree{t:02}-wood-appearance')['decision'] == 'APPROVED', 'appearance')
        card = next(c for c in gallery['cards'] if c['id'] == f'croisement03-tree{t:02}-wood-appearance')
        worker = next(m for m in card['models'] if m['path'].endswith('worker.blend')); require(sha(worker['path']) == worker['sha256'], 'Approved worker drift')
        rep = json.loads((V2 / f'trees/tree{t:02}/export-v2/report.json').read_text()); require(rep['source_sha256'] == worker['sha256'] and all(rep['images_exact'].values()), 'export binding')
    for cid, opt in [('croisement03-trees02-09-crown-policy', 'W'), ('croisement03-trees02-09-owner-mapping', None)]:
        c = next(x for x in a1['cards'] if x['id'] == cid); require(c['decision'] == 'APPROVED' and (opt is None or c['option'] == opt), cid)
    stage_receipt = json.loads((STAGE_IN / 'receipt.json').read_text()); par = json.loads((PAR / 'receipt.json').read_text())
    require(sha(MAP) == par['live_map_sha256'], 'Live map advanced since parity-v3; rebuild parity/stage')
    for p, h in stage_receipt['live_guards'].items(): require(sha(p) == h, 'Live guard drift ' + p)
    staged_map = json.loads((STAGE_IN / 'croisement03.rhlos-map.json').read_text())
    retired = stage_receipt['retired_native_assets']; require(len(retired) == 13 and 'croisement03-group-012' not in retired, 'retired set')
    # ---- library payload
    sa = STAGE_IN / 'map-assets/3d-assets'
    payload = [f'3d-assets/croisement03/{aid}/{n}' for aid in IDS for n in ('asset.json', 'model.glb')]
    for rel in payload: require((sa / rel[len('3d-assets/'):]).is_file() and not (LIB / rel).exists(), 'payload ' + rel)
    for aid in IDS: require(not (LIB / '3d-assets/croisement03' / aid).exists(), 'Library already has ' + aid)
    # ---- scene (rebased: equals live minus retired plus 8)
    map_bytes = MAP.read_bytes(); live = json.loads(map_bytes)
    expected = copy.deepcopy(live)
    expected['assetSources'] = [r for r in live['assetSources'] if r['id'] not in retired] + [r for r in staged_map['assetSources'] if r['id'] in IDS]
    expected['placements'] = [p for p in live['placements'] if not set(p['assets']) & set(retired)] + [p for p in staged_map['placements'] if set(p['assets']) & set(IDS)]
    require(expected == staged_map, 'Staged map is not exactly live - retired + 8 trees')
    for ref in [r for r in staged_map['assetSources'] if r['id'] in IDS]:
        require(sha(sa / ref['descriptor'][len('3d-assets/'):]) == ref['descriptor_sha256'] and sha(sa / ref['model'][len('3d-assets/'):]) == ref['model_sha256'], 'staged pins')
    indent = 2 if map_bytes.startswith(b'{\n  ') else None
    enc = lambda doc: ((json.dumps(doc, indent=indent) + '\n') if indent else (json.dumps(doc) + '\n')).encode()
    require(enc(live) == map_bytes, 'Live scene encoding not reproducible')
    STAGE.mkdir(parents=True); stage_map = STAGE / 'croisement03.rhlos-map.json'; stage_map.write_bytes(enc(staged_map))
    # ---- index (+8 rows LAST)
    index_bytes = INDEX.read_bytes(); live_index = json.loads(index_bytes); require(encoded(live_index) == index_bytes, 'Live index encoding')
    rows = discover_asset_index(sa, descriptors=[f'croisement03/{aid}/asset.json' for aid in IDS])['assets']
    require(sorted(r['id'] for r in rows) == IDS and not any(x['id'] in IDS for x in live_index['assets']), 'index rows')
    merged = {'version': live_index['version'], 'assets': sorted(live_index['assets'] + rows, key=lambda e: e['id'])}
    files = {f'croisement03/{aid}/{n}': sa / 'croisement03' / aid / n for aid in IDS for n in ('asset.json', 'model.glb')}
    validate_asset_index(LIB / '3d-assets', merged, files=files)
    stage_index = STAGE / 'index.json'; stage_index.write_bytes(encoded(merged))
    kept = [x for x in merged['assets'] if x['id'] not in IDS]
    require([json.dumps(x, sort_keys=True) for x in kept] == [json.dumps(x, sort_keys=True) for x in live_index['assets']], 'Live index rows changed')
    dump(W / f'index-preservation{SFX}.json', dict(live_index_sha256=sha(INDEX), live_rows=len(live_index['assets']), added_rows=IDS, retired_rows_kept=retired,
                                            all_live_rows_identical=True, staged_index_sha256=sha(stage_index)))
    dump(W / f'scene-preservation{SFX}.json', dict(live_scene_sha256=sha(MAP), removed=retired, added=IDS, kept_group_012=True,
                                            other_fields_identical=True, staged_scene_sha256=sha(stage_map)))
    # ---- private strict validation (overlay = live library + 8 staged asset dirs + staged scene/index)
    (W / f'baseline{SFX}').mkdir(); shutil.copyfile(MAP, W / f'baseline{SFX}/croisement03.rhlos-map.json'); os.symlink(LIB, W / f'baseline-library{SFX}')
    P = W / f'private-library{SFX}'; P.mkdir()
    for item in LIB.iterdir():
        if item.name not in ('3d-assets', 'scenes'): os.symlink(item, P / item.name)
    (P / '3d-assets').mkdir(); (P / 'scenes').mkdir()
    for item in (LIB / '3d-assets').iterdir():
        if item.name not in ('index.json', 'croisement03'): os.symlink(item, P / '3d-assets' / item.name)
    (P / '3d-assets/croisement03').mkdir()
    for item in (LIB / '3d-assets/croisement03').iterdir(): os.symlink(item, P / '3d-assets/croisement03' / item.name)
    for aid in IDS: os.symlink(sa / 'croisement03' / aid, P / '3d-assets/croisement03' / aid)
    for item in (LIB / 'scenes').iterdir():
        if item.name != 'croisement03.rhlos-map.json': os.symlink(item, P / 'scenes' / item.name)
    os.symlink(stage_index, P / '3d-assets/index.json'); os.symlink(stage_map, P / 'scenes/croisement03.rhlos-map.json')
    subprocess.run(['prlimit', '--as=8589934592', 'node', '--max-old-space-size=4096', str(V2 / 'integration/validate.mjs'), str(stage_map), str(P),
                    str(W / f'baseline{SFX}/croisement03.rhlos-map.json'), str(W / f'baseline-library{SFX}'), str(W / f'private-validation{SFX}.json')], cwd=LE, check=True)
    pv = json.loads((W / f'private-validation{SFX}.json').read_text()); require(pv['status'].startswith('PASS'), 'Private validation')
    # ---- retention bundle
    retained = [(p, 'user approval receipt') for p in APPROVALS] + [(V2 / 'gallery/manifest.json', 'approved appearance gallery manifest'),
                (V2.parent / 'trees-completion-oct22-v1/gallery/manifest.json', 'approved fill-input/wind/integration gallery manifest'),
                (R2 / 'approved-hub-v17-v23-plus-two-v1/verified-scope.json', 'geometry verified scope'),
                (R2 / 'tree08-metadata-derivative-v2/root-review.json', 'tree08 metadata derivative root review'),
                (V2 / 'status.md', 'round-2 status'), (W / 'prepare.py', 'preparation recipe'), (W / 'execute_transaction.py', 'executor'),
                (V2 / 'integration/validate.mjs', 'strict validator')]
    for f in sorted((V2 / 'tools').glob('*')):
        if f.is_file(): retained.append((f, 'lane tool'))
    for f in sorted((V2 / 'catalog').glob('*')): retained.append((f, 'tree05 lane catalog/inventory/review derivative'))
    for t in range(2, 10):
        T = V2 / f'trees/tree{t:02}'
        member = json.loads((R2 / 'approved-hub-v17-v23-plus-two-v1/verified-scope.json').read_text())['effective_assets'][f'croisement03-tree-{t:02}']
        retained.append((Path(member['model'].replace('/work/croisement03-refinement/', '/work/active/croisement03/')), 'approved geometry master'))
        for f in sorted(T.rglob('*')):
            rel = f.relative_to(T).as_posix()
            if not f.is_file() or 'export-v1' in rel or '/projection/' in rel or rel.endswith('.blend1'): continue
            retained.append((f, 'tree chain (normalization, packet, generation, review, bake, restored editable, guards, export-v2)'))
        for f in sorted((V2 / f'renders/tree{t:02}').glob('*')): retained.append((f, 'approved appearance review renders'))
        retained.append((V2 / f'sheets/tree{t:02}-appearance.png', 'appearance card image')); retained.append((V2 / f'sheets/tree{t:02}-evidence.png', 'evidence card image'))
    for f in sorted(PAR.rglob('*')):
        if f.is_file(): retained.append((f, 'parity-v3 metadata proposals'))
    for f in [STAGE_IN / 'receipt.json'] + [p for p in sorted((STAGE_IN / 'map-assets/3d-assets/croisement03').rglob('*')) if p.is_file()]:
        retained.append((f, 'staged canonical payload'))
    for f in sorted((V2 / 'integration/stage-v3-equivalence').glob('*')): retained.append((f, 'export vs staged equivalence'))
    for name in (f'index-preservation{SFX}.json', f'scene-preservation{SFX}.json', f'private-validation{SFX}.json'): retained.append((W / name, 'preservation/validation proof'))
    files_out = []; seen = set()
    for src, role in retained:
        src = Path(src); require(src.is_file() and not src.is_symlink(), 'retained input ' + str(src))
        rel = 'bundle/' + src.relative_to(ROOT).as_posix()
        if rel in seen: continue
        seen.add(rel); dst = BUNDLE / rel; dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst)
        require(sha(dst) == sha(src), 'copy ' + str(src)); files_out.append(dict(path=rel, sha256=sha(dst), bytes=dst.stat().st_size, role=role, source=str(src)))
    by_src = {f['source']: f'{BUNDLE_NAME}/' + f['path'] for f in files_out}
    new_assets = []
    for t in range(2, 10):
        aid = f'croisement03-tree-{t:02}'; ref = next(r for r in staged_map['assetSources'] if r['id'] == aid)
        T = V2 / f'trees/tree{t:02}'; worker = T / 'wood-input/source-restored-fill-v1/worker.blend'
        new_assets.append(dict(asset_id=aid, published_library_entry=f'level-editor/library/{ref["model"]}', published_sha256=ref['model_sha256'],
            published_descriptor_sha256=ref['descriptor_sha256'], editable=by_src[str(worker)], editable_sha256=sha(worker),
            approvals={'geometry': 'approved-hub-v17-v23-plus-two-v1', 'fill_input': f'croisement03-tree{t:02}-wood-fill-input', 'appearance': f'croisement03-tree{t:02}-wood-appearance',
                       'crown_policy': 'W', 'owner_mapping': 'croisement03-trees02-09-owner-mapping'},
            retired_baseline_groups=next(r['retired'] for r in par['reports'] if r['asset'] == aid),
            generation=by_src[str(T / 'wood-input/packet/generation-run.json')], whole_map_complete=False))
    bundle_manifest = dict(schema_version=1, map='croisement03', bundle=BUNDLE_NAME, status='PREPARED_TREES02_09_PUBLICATION_BUNDLE', assets=new_assets,
                           files=[{k: v for k, v in f.items() if k != 'source'} for f in files_out])
    bundle_retention = W / f'bundle-retention-final{SFX}.json'; dump(bundle_retention, bundle_manifest)
    prior_bytes = FINAL_MANIFEST.read_bytes(); prior = json.loads(prior_bytes)
    # The live manifest's encoding is preserved (another publisher may have rewritten it with indent=1).
    indent_live = next((i for i in (2, 1) if (json.dumps(prior, indent=i) + '\n').encode() == prior_bytes), None)
    require(indent_live is not None, 'Prior retention serialization not reproducible')
    require(not any(x['asset_id'] in IDS for x in prior['assets']) and not FINAL_BUNDLE.exists(), 'Already retained')
    updated = copy.deepcopy(prior); updated['assets'] = prior['assets'] + new_assets
    added = [dict(path=f'{BUNDLE_NAME}/{f["path"]}', sha256=f['sha256'], bytes=f['bytes'], role=f['role']) for f in files_out]
    added.append(dict(path=f'{BUNDLE_NAME}/retention.json', sha256=sha(bundle_retention), bytes=bundle_retention.stat().st_size, role='bundle manifest'))
    updated['files'] = prior['files'] + added
    updated['trees02_09_oct23_update'] = dict(status='PREPARED_ROOT_TRANSACTION_PENDING', parent_retention_sha256=sha(FINAL_MANIFEST), bundle=BUNDLE_NAME, added_assets=IDS,
        added_files=len(added), prior_assets_preserved=len(prior['assets']), prior_file_records_preserved=len(prior['files']),
        limitations=['Wood only (crown policy W); native canopy sprites are the crowns.', 'Retired baseline groups keep their library files and palette rows (no deletions).',
                     'Generated bark: right-hand-view erasure excluded from the bake; unseen in-island texels nearest-filled (disclosed on approved cards).', 'No whole-map completion claim.'])
    final_manifest = W / f'final-retention{SFX}.json'; final_manifest.write_text(json.dumps(updated, indent=indent_live) + '\n')
    final_text = final_manifest.read_text()
    for key in ('assets', 'files'):
        prior_text = json.dumps(prior[key], indent=indent_live)[:-1 - indent_live].replace('\n', '\n' + ' ' * indent_live)
        require(prior_text in final_text, f'Prior {key} records not verbatim')
    require(updated['assets'][:len(prior['assets'])] == prior['assets'] and updated['files'][:len(prior['files'])] == prior['files'], 'Prior records changed')
    require({k: v for k, v in updated.items() if k not in ('assets', 'files', 'trees02_09_oct23_update')} == {k: v for k, v in prior.items() if k not in ('assets', 'files', 'trees02_09_oct23_update')}, 'Prior fields changed')
    records = [dict(source=str(BUNDLE / f['path']), target=str(FINAL_BUNDLE / f['path']), old_sha256=None, new_sha256=f['sha256'], operation='create', kind='retention_bundle_file') for f in files_out]
    records.append(dict(source=str(bundle_retention), target=str(FINAL_BUNDLE / 'retention.json'), old_sha256=None, new_sha256=sha(bundle_retention), operation='create', kind='retention_bundle_manifest'))
    records.append(dict(source=str(final_manifest), target=str(FINAL_MANIFEST), old_sha256=sha(FINAL_MANIFEST), new_sha256=sha(final_manifest), operation='replace', kind='retention_manifest'))
    for rel in payload:
        records.append(dict(source=str(sa / rel[len('3d-assets/'):]), target=str(LIB / rel), old_sha256=None, new_sha256=sha(sa / rel[len('3d-assets/'):]), operation='create', kind='library_' + Path(rel).name.replace('.', '_')))
    records.append(dict(source=str(stage_map), target=str(MAP), old_sha256=sha(MAP), new_sha256=sha(stage_map), operation='replace', kind='scene'))
    records.append(dict(source=str(stage_index), target=str(INDEX), old_sha256=sha(INDEX), new_sha256=sha(stage_index), operation='replace', kind='asset_index'))
    require(len({r['target'] for r in records}) == len(records) and records[-1]['target'] == str(INDEX), 'Index must be last / no duplicates')
    protected = {}
    for ref in staged_map['assetSources']:
        if ref['id'] in IDS: continue
        for key in ('model', 'descriptor'):
            require(sha(LIB / ref[key]) == ref[key + '_sha256'], 'Live pin drift ' + ref[key]); protected[str(LIB / ref[key])] = ref[key + '_sha256']
    counts = {}
    for r in records: counts[r['kind']] = counts.get(r['kind'], 0) + 1
    budget = sum(Path(r['source']).stat().st_size + (Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in records)
    plan = dict(status='PREPARED_NOT_APPLIED', map='croisement03', asset_ids=IDS, retired_native_assets=retired,
                scope=('Publish the 8 approved Tree02-09 wood assets (layered bark, crown policy W), replace the 13 baseline groups in the croisement03 map '
                       '(group 012 keeps its baseline visual), add 8 index rows (index LAST) and retain the full chain additively.'),
                library=str(LIB), final_bundle=str(FINAL_BUNDLE), final_manifest=str(FINAL_MANIFEST), records=records, protected=protected,
                proofs=[dict(path=str(p), sha256=sha(p)) for p in list(APPROVALS) + [V2 / 'gallery/manifest.json', W / f'index-preservation{SFX}.json', W / f'scene-preservation{SFX}.json', W / f'private-validation{SFX}.json']],
                counts=dict(records=len(records), by_kind=counts, retained_prior_assets=len(prior['assets']), retained_prior_file_records=len(prior['files'])),
                budget=dict(backup_and_incoming_bytes=budget, reserve_bytes=10 * 1024**3, required_free_bytes=budget + 10 * 1024**3),
                index_last=True, canonical_writes=False, browser_packet=str(W / ('browser-packet-v1' if VERSION == 'v1' else 'browser-packet-' + VERSION)),
                version=VERSION, private_validation=str(W / f'private-validation{SFX}.json'), baseline_map=str(W / f'baseline{SFX}/croisement03.rhlos-map.json'), baseline_library=str(W / f'baseline-library{SFX}'),
                supersedes=(str(W / 'root-transaction-oct23-v1/plan.json') if VERSION != 'v1' else None),
                limitations=['Per-file atomicity; quiescent readers required.', 'Live index/scene/retention pinned whole-file: any drift -> re-prepare (rebase).',
                             'No lossy/preview derivatives (Tree25 precedent); a later lossy refresh is a separate step.'])
    OUT.mkdir(); dump(OUT / 'plan.json', plan)
    dump(OUT / 'executor-pins.json', {str(W / n): sha(W / n) for n in ['prepare.py', 'execute_transaction.py', 'core/transaction.py', 'core/restart44_static_transaction.py']})
    print(json.dumps(dict(status='PLAN_WRITTEN', plan_sha256=sha(OUT / 'plan.json'), records=len(records), by_kind=counts, bundle_bytes=sum(f['bytes'] for f in files_out))))


if __name__ == '__main__':
    main()

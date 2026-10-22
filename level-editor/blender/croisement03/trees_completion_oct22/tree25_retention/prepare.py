"""Prepare (never apply) the additive Croisement03 Tree25 static retention.

python3 -I prepare.py        (writes only inside this directory; refuses if bundle/ or plan exists)

Tree25 (croisement03-tree-25) is already installed in the library (model 834dd8a2, Oct 6
promotion) and is NOT re-published here: no library, scene or index byte is written. This plan
only adds the approved editable master, its approvals, the export chain and the historical
install/browser proofs to work/final/croisement03 and appends one asset row to the live
retention manifest. The retention manifest replace is the LAST record (it plays the role the
index plays in library publications); it is rebased on the live manifest at prepare time and
the executor refuses if that manifest changed since.

Approval binding (verified here against current bytes):
  GEOMETRY  restart2/geometry-approval-v11-tree25-cluster-v6/user-approval.json  card geometry-croisement03-tree-25
  APPEARANCE restart2/texture-approval-v12-tree25-cluster-v6/user-approval.json  card texture-croisement03-tree-25
  both bind model_sha256 9e8ece3c... = texture-batch-v7/croisement03-tree-25/experiment/cluster-geometry-v6/worker.blend
Chain: worker.blend --restart2_export_approved_tree25_cluster_v2.py--> export caa14fea --stage--> installed 834dd8a2.
caa14fea vs 834dd8a2: identical nodes, mesh primitive accessor bytes and image bytes; materials equal after resolving the
staged texture de-duplication (7 -> 4 texture records). Re-export of the editable was NOT re-run (recorded limitation).
"""
from pathlib import Path
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys

W = Path(__file__).resolve().parent
TC = W.parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
assert (ROOT / 'Cargo.toml').is_file()
LE = ROOT / 'level-editor'
LIB = LE / 'library'
R2 = LE / 'work/active/croisement03/restart2'
C2B = LE / 'work/active/croisement02/restart3-review-batches'
LANE = TC.parent
FINAL = LE / 'work/final/croisement03'
FINAL_MANIFEST = FINAL / 'retention.json'
BUNDLE_NAME = 'tree25-static-oct22-v1'
FINAL_BUNDLE = FINAL / BUNDLE_NAME
BUNDLE = W / 'bundle' / BUNDLE_NAME
OUT = W / 'root-transaction-oct22-v1'
AID = 'croisement03-tree-25'
EDITABLE = R2 / 'texture-batch-v7/croisement03-tree-25/experiment/cluster-geometry-v6/worker.blend'
EDITABLE_SHA = '9e8ece3cc693a2ef387333c762e8a85d2cc3fa808a7726c821bebd9233cb0272'
INSTALLED_MODEL_SHA = '834dd8a2b112e377dca92fdd804a480fddedf73a0dbf6304a026e678a79b336f'
INSTALLED_DESCRIPTOR_SHA = 'fa6b2d324be40750f59fb12886a0b615f71337ac653502f2620124ab85a516c7'
EXPORT_MODEL_SHA = 'caa14fea9e9b434861cc4689c2cbc0b2931032f4a09c8ee4251fc5f16fa04154'
CHAIN = R2 / 'tree25-cluster-integration-v2'
RECEIPTS = {
    'geometry': (R2 / 'geometry-approval-v11-tree25-cluster-v6/user-approval.json', 'geometry-croisement03-tree-25', 'geometry'),
    'appearance': (R2 / 'texture-approval-v12-tree25-cluster-v6/user-approval.json', 'texture-croisement03-tree-25', 'texture'),
}
SUPPORT = [R2 / 'geometry-approval-v11-tree25-cluster-v6/scope.json', R2 / 'texture-approval-v12-tree25-cluster-v6/scope.json',
           C2B / 'batch-v11/user-approval.json', C2B / 'batch-v11/coordinator-approval-verified.json',
           C2B / 'batch-v12/user-approval.json', C2B / 'batch-v12/coordinator-approval-verified.json']
RECIPES = ['level-editor/blender/croisement03/restart2_export_approved_tree25_cluster_v2.py',
           'level-editor/blender/croisement03/restart2_stage_tree25_cluster.py',
           'level-editor/blender/croisement03/restart2_promote_tree25.py',
           'level-editor/blender/croisement03/restart2_tree25_metadata_parity.mjs',
           'level-editor/blender/croisement03/restart2_verify_tree25_live.mjs',
           'level-editor/blender/croisement03/restart2_prepare_tree25_browser.py',
           'level-editor/blender/croisement03/restart2_tree25_derivative_views.py']
# Snapshots of the Oct 6 live library/palette and promotion backups of unrelated previous bytes are not provenance of
# Tree25 itself; they are excluded (sizes recorded in the plan).
CHAIN_EXCLUDE = ['stage-v1/palette-before.json', 'stage-v1/promotion-library-index.json', 'stage-v1/promotion-backup',
                 'stage-v1/input', 'stage-v1/canonical', 'stage-v1/browser-preparation-v1/library',
                 'stage-v1/map-assets/3d-assets/croisement03/croisement03-tree-25/model.glb']


def sha(p):
    p = Path(p)
    if not p.exists():
        return None
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require(ok, message):
    if not ok:
        raise SystemExit('REFUSED: ' + message)


def load(p):
    return json.loads(Path(p).read_text())


def dump(p, data):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(data, indent=2) + '\n')


def members(doc, card_id):
    out = []

    def walk(o, card=None):
        if isinstance(o, dict):
            card = o.get('card_id', card)
            if o.get('asset_id') == AID and card == card_id:
                out.append(o)
            for v in o.values():
                walk(v, card)
        elif isinstance(o, list):
            for v in o:
                walk(v, card)
    walk(doc)
    return out


def main():
    require(not BUNDLE.exists() and not OUT.exists(), 'Already prepared; use a new version directory')
    free = shutil.disk_usage(W).free
    require(free >= 10 * 1024 ** 3 + 2 * 1024 ** 3, 'Disk reserve')
    # ---- approvals bind the exact editable bytes
    require(sha(EDITABLE) == EDITABLE_SHA, 'Approved editable bytes changed')
    approvals = {}
    for scope, (receipt, card, kind) in RECEIPTS.items():
        doc = load(receipt)
        require(str(doc.get('status')).lower() == 'approved' and doc.get('approved_by') == 'user', 'Receipt not user-approved ' + str(receipt))
        found = members(doc, card)
        require(len(found) == 1 and found[0]['model_sha256'] == EDITABLE_SHA and found[0]['scope'] == kind, f'{scope} member binding')
        approvals[scope] = {'receipt': str(receipt), 'receipt_sha256': sha(receipt), 'card_id': card,
                            'exact_user_text': doc.get('exact_user_text'), 'approved_at': doc.get('approved_at'),
                            'model_sha256': found[0]['model_sha256'], 'review_revision': found[0]['review_revision'],
                            'scope_description': found[0]['scope_description']}
    for scope_file, receipt in [(SUPPORT[0], RECEIPTS['geometry'][0]), (SUPPORT[1], RECEIPTS['appearance'][0])]:
        s = load(scope_file)
        if 'model_sha256' in s:
            require(s['model_sha256'] == EDITABLE_SHA, 'scope.json model pin ' + str(scope_file))
    # ---- installed bytes, index row and scene pin (row-level: the index/scene are rewritten by other sessions)
    lib_model = LIB / '3d-assets/croisement03' / AID / 'model.glb'
    lib_desc = LIB / '3d-assets/croisement03' / AID / 'asset.json'
    require(sha(lib_model) == INSTALLED_MODEL_SHA and sha(lib_desc) == INSTALLED_DESCRIPTOR_SHA, 'Installed Tree25 bytes changed')
    require(sorted(x.name for x in lib_model.parent.iterdir()) == ['asset.json', 'model.glb'], 'Unexpected Tree25 library files')
    index = load(LIB / '3d-assets/index.json')
    rows = [a for a in index['assets'] if a['id'] == AID]
    require(len(rows) == 1 and rows[0]['descriptor_sha256'] == INSTALLED_DESCRIPTOR_SHA, 'Index row')
    scene = load(LIB / 'scenes/croisement03.rhlos-map.json')
    refs = [r for r in scene['assetSources'] if r['id'] == AID]
    require(len(refs) == 1 and refs[0]['model_sha256'] == INSTALLED_MODEL_SHA and refs[0]['descriptor_sha256'] == INSTALLED_DESCRIPTOR_SHA, 'Scene pin')
    placements = [p for p in scene['placements'] if AID in p.get('assets', [])]
    require(len(placements) == 1, 'Scene placement')
    # ---- chain evidence
    require(sha(CHAIN / 'assets' / AID / 'model.glb') == EXPORT_MODEL_SHA, 'Export bytes')
    proof = load(CHAIN / 'export-proof.json')
    require(proof['model_sha256'] == EDITABLE_SHA and proof['files'][f'assets/{AID}/model.glb'] == EXPORT_MODEL_SHA, 'Export proof binding')
    promotion = load(CHAIN / 'stage-v1/promotion.json')
    require(promotion['status'] == 'APPLIED' and any(f.get('source_sha256') == INSTALLED_MODEL_SHA for f in promotion['files']), 'Promotion record')
    require(load(CHAIN / 'stage-v1/final-installed-verification.json')['model_sha256'] == INSTALLED_MODEL_SHA, 'Installed verification')
    tools = TC / 'tools'
    cmp = subprocess.run([sys.executable, '-I', str(tools / 'glb_compare.py'), str(CHAIN / 'assets' / AID / 'model.glb'), str(lib_model),
                          str(W / 'export-vs-installed.json')], check=True, capture_output=True, text=True)
    c = load(W / 'export-vs-installed.json')
    require(c['nodes_equal'] and c['mesh_primitives_equal'] and c['images_equal'], 'Export/installed structural drift')
    mat = json.loads(subprocess.run([sys.executable, '-I', str(tools / 'glb_material_resolve.py'), str(CHAIN / 'assets' / AID / 'model.glb'),
                                     str(lib_model)], check=True, capture_output=True, text=True).stdout)
    require(mat['materials_equal_after_texture_resolution'], 'Material drift')
    dump(W / 'export-vs-installed-materials.json', mat)
    chain_reproduction = {'status': 'STRUCTURALLY_EQUIVALENT_NOT_REEXPORTED',
                          'approved_editable_sha256': EDITABLE_SHA, 'export_model_sha256': EXPORT_MODEL_SHA,
                          'installed_model_sha256': INSTALLED_MODEL_SHA,
                          'equal': ['nodes', 'mesh primitive accessor bytes (all attributes + indices)', 'image bytes',
                                    'materials after resolving texture records'],
                          'differs': 'texture/sampler record de-duplication only (7 -> 4)',
                          'comparison': 'export-vs-installed.json', 'materials': 'export-vs-installed-materials.json',
                          'limitation': 'The recorded export recipe was not re-run on the editable in this preparation.'}
    dump(W / 'chain-reproduction.json', chain_reproduction)
    # ---- bundle
    retained = []
    for scope, (receipt, _, _) in RECEIPTS.items():
        retained.append((receipt, 'user approval receipt (' + scope + ')'))
    for f in SUPPORT:
        retained.append((f, 'approval scope / batch receipt / coordinator verification'))
    for f in sorted(x for x in EDITABLE.parent.rglob('*') if x.is_file()):
        retained.append((f, 'approved editable master and its review evidence (cluster-geometry-v6)'))
    excluded = {}
    for f in sorted(x for x in CHAIN.rglob('*') if x.is_file()):
        rel = f.relative_to(CHAIN).as_posix()
        hit = next((e for e in CHAIN_EXCLUDE if rel == e or rel.startswith(e + '/')), None)
        if hit:
            excluded[hit] = excluded.get(hit, 0) + f.stat().st_size
            continue
        retained.append((f, 'export/stage/promotion chain and historical install + browser proofs (tree25-cluster-integration-v2)'))
    for rel in RECIPES:
        retained.append((ROOT / rel, 'recipe'))
    retained.append((LANE / 'tree25-prior-static-reconciliation-oct21-v1.json', 'C3 lane static reconciliation'))
    retained.append((lib_desc, 'installed canonical descriptor (unchanged by this plan)'))
    for name in ['prepare.py', 'execute_transaction.py', 'export-vs-installed.json', 'export-vs-installed-materials.json',
                 'chain-reproduction.json']:
        retained.append((W / name, 'retention preparation record'))
    for name in ['glb_compare.py', 'glb_material_resolve.py']:
        retained.append((tools / name, 'chain comparison tool'))
    seen, files = {}, []
    for source, role in retained:
        source = Path(source)
        require(source.is_file() and not source.is_symlink(), 'Missing retained input ' + str(source))
        rel = ('bundle/' + source.relative_to(ROOT).as_posix()) if source.is_relative_to(ROOT) else None
        require(rel is not None, 'Outside root ' + str(source))
        if rel in seen:
            continue
        target = BUNDLE / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        digest = sha(target)
        require(digest == sha(source), 'Copy mismatch ' + str(source))
        seen[rel] = True
        files.append({'path': rel, 'sha256': digest, 'bytes': target.stat().st_size, 'role': role, 'source': str(source)})
    require(sha(EDITABLE) == EDITABLE_SHA, 'Editable changed during copy')
    by_source = {f['source']: f'{BUNDLE_NAME}/' + f['path'] for f in files}
    row = {'asset_id': AID, 'display_name': 'Woodland Tree 25 (southeast spreading tree, irregular cluster crown)',
           'published_library_entry': f'level-editor/library/3d-assets/croisement03/{AID}/model.glb',
           'published_sha256': INSTALLED_MODEL_SHA, 'published_descriptor_sha256': INSTALLED_DESCRIPTOR_SHA,
           'editable': by_source[str(EDITABLE)], 'editable_sha256': EDITABLE_SHA,
           'approvals': {k: {'receipt': by_source[v['receipt']], 'card_id': v['card_id'], 'scope': v['scope_description'],
                             'review_revision': v['review_revision']} for k, v in approvals.items()},
           'candidate_chain': {'export_model': by_source[str(CHAIN / 'assets' / AID / 'model.glb')], 'export_model_sha256': EXPORT_MODEL_SHA,
                               'recipe': [by_source[str(ROOT / r)] for r in RECIPES[:3]],
                               'reproduction': f'{BUNDLE_NAME}/' + 'bundle/' + (W / 'chain-reproduction.json').relative_to(ROOT).as_posix()},
           'reproduction_scope': ('Installed model is structurally identical to the approved export (geometry, images, nodes; materials '
                                  'after texture de-duplication). Editable not re-exported in this preparation.'),
           'runtime_verification': ('Historical: Oct 6 guarded promotion + normal HTTP delivery (final-installed-verification.json, '
                                    'live-browser-v2-proof.json). Current normal-editor proof: frozen trees-completion-oct22-v1/'
                                    'tree25-browser-packet-v1 (not run).'),
           'excludes': 'Wind (native Arbre01 canopy animation unbound), gameplay draft parity, mission states',
           'source_parts': ['building-046'], 'whole_map_complete': False}
    bundle_manifest = {'schema_version': 1, 'map': 'croisement03', 'bundle': BUNDLE_NAME,
                       'status': 'PREPARED_TREE25_STATIC_RETENTION_BUNDLE', 'asset': row,
                       'files': [{k: v for k, v in f.items() if k != 'source'} for f in files]}
    bundle_retention = W / 'bundle-retention-final.json'
    dump(bundle_retention, bundle_manifest)
    prior_bytes = FINAL_MANIFEST.read_bytes()
    prior = json.loads(prior_bytes)
    require(json.dumps(prior, indent=2).encode() + b'\n' == prior_bytes, 'Prior retention serialization')
    require(not any(a['asset_id'] == AID for a in prior['assets']), 'Tree25 already retained')
    require(not FINAL_BUNDLE.exists(), 'Final bundle already exists')
    updated = copy.deepcopy(prior)
    updated['assets'] = prior['assets'] + [row]
    added = [{'path': f'{BUNDLE_NAME}/{f["path"]}', 'sha256': f['sha256'], 'bytes': f['bytes'], 'role': f['role']} for f in files]
    added.append({'path': f'{BUNDLE_NAME}/retention.json', 'sha256': sha(bundle_retention), 'bytes': bundle_retention.stat().st_size,
                  'role': 'bundle manifest'})
    updated['files'] = prior['files'] + added
    updated['tree25_static_oct22_update'] = {
        'status': 'PREPARED_ROOT_TRANSACTION_PENDING', 'parent_retention_sha256': sha(FINAL_MANIFEST), 'bundle': BUNDLE_NAME,
        'added_assets': [AID], 'added_files': len(added), 'prior_assets_preserved': len(prior['assets']),
        'prior_file_records_preserved': len(prior['files']), 'library_writes': False,
        'limitations': ['Static only: native Arbre01 canopy animation overlapping Tree25 is unbound (wind decision pending).',
                        'Editable not re-exported; installed bytes proven structurally equal to the approved export.',
                        'Current normal-editor proof pending (frozen tree25-browser-packet-v1).', 'No whole-map completion claim.']}
    require(updated['assets'][:len(prior['assets'])] == prior['assets'] and updated['files'][:len(prior['files'])] == prior['files'],
            'Prior rows changed')
    require({k: v for k, v in updated.items() if k not in {'assets', 'files', 'tree25_static_oct22_update'}} ==
            {k: v for k, v in prior.items() if k not in {'assets', 'files', 'tree25_static_oct22_update'}}, 'Prior fields changed')
    final_manifest = W / 'final-retention.json'
    dump(final_manifest, updated)
    records = [{'source': str(BUNDLE / f['path']), 'target': str(FINAL_BUNDLE / f['path']), 'old_sha256': None,
                'new_sha256': f['sha256'], 'operation': 'create', 'kind': 'retention_bundle_file'} for f in files]
    records.append({'source': str(bundle_retention), 'target': str(FINAL_BUNDLE / 'retention.json'), 'old_sha256': None,
                    'new_sha256': sha(bundle_retention), 'operation': 'create', 'kind': 'retention_bundle_manifest'})
    records.append({'source': str(final_manifest), 'target': str(FINAL_MANIFEST), 'old_sha256': sha(FINAL_MANIFEST),
                    'new_sha256': sha(final_manifest), 'operation': 'replace', 'kind': 'retention_manifest'})
    require(len({r['target'] for r in records}) == len(records) and records[-1]['target'] == str(FINAL_MANIFEST), 'Record order')
    protected = {str(lib_model): INSTALLED_MODEL_SHA, str(lib_desc): INSTALLED_DESCRIPTOR_SHA, str(EDITABLE): EDITABLE_SHA}
    for scope, v in approvals.items():
        protected[v['receipt']] = v['receipt_sha256']
    counts = {}
    for r in records:
        counts[r['kind']] = counts.get(r['kind'], 0) + 1
    budget = sum(Path(r['source']).stat().st_size for r in records) + FINAL_MANIFEST.stat().st_size
    plan = {'status': 'PREPARED_NOT_APPLIED', 'map': 'croisement03', 'asset_ids': [AID],
            'scope': ('Additive retention of the already-installed approved static Tree25: editable master, approvals, export/stage '
                      'chain and historical proofs into work/final/croisement03/' + BUNDLE_NAME + ', plus one appended row in the '
                      'live retention manifest (replaced LAST). No library, scene or index write.'),
            'library': str(LIB), 'final_bundle': str(FINAL_BUNDLE), 'final_manifest': str(FINAL_MANIFEST),
            'records': records, 'protected': protected,
            'row_level_live_checks': {'index_row': {'id': AID, 'descriptor_sha256': INSTALLED_DESCRIPTOR_SHA},
                                      'scene_ref': {'id': AID, 'model_sha256': INSTALLED_MODEL_SHA, 'descriptor_sha256': INSTALLED_DESCRIPTOR_SHA}},
            'approvals': approvals, 'excluded_chain_snapshots_bytes': excluded,
            'proofs': [{'path': str(x), 'sha256': sha(x)} for x in [W / 'chain-reproduction.json', W / 'export-vs-installed.json',
                                                                      W / 'export-vs-installed-materials.json', bundle_retention]],
            'counts': {'records': len(records), 'by_kind': counts, 'retention_new_files': len(files) + 1,
                       'retained_prior_assets': len(prior['assets']), 'retained_prior_file_records': len(prior['files'])},
            'budget': {'backup_and_incoming_bytes': budget, 'reserve_bytes': 10 * 1024 ** 3, 'required_free_bytes': budget + 10 * 1024 ** 3},
            'manifest_last': True, 'library_writes': False, 'canonical_writes': False,
            'browser_packet': str(TC / 'tree25-browser-packet-v1'),
            'limitations': ['Per-file atomicity; quiescent work/final readers required.',
                            'If work/final/croisement03/retention.json changes before apply (other sessions), re-run prepare in a new '
                            'version directory (rebase); the executor refuses stale manifests.']}
    OUT.mkdir()
    dump(OUT / 'plan.json', plan)
    pins = {str(W / n): sha(W / n) for n in ['prepare.py', 'execute_transaction.py', 'core/transaction.py', 'core/restart44_static_transaction.py']}
    dump(OUT / 'executor-pins.json', pins)
    print(json.dumps({'status': 'PLAN_WRITTEN', 'plan_sha256': sha(OUT / 'plan.json'), 'records': len(records), 'by_kind': counts,
                      'bundle_bytes': sum(f['bytes'] for f in files)}))


if __name__ == '__main__':
    main()

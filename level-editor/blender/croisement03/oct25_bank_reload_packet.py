"""Derive v3 without altering either launched packet; no browser or publication."""
from pathlib import Path
import hashlib
import json
import shutil
from bank_packet_identity_check import check_packet, check_phase

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / 'level-editor/work/active/croisement03/recovery-oct12-v1/bank-publication-bank-oct24-v1'
SRC, DST = BASE / 'browser-packet-v2', BASE / 'browser-packet-v3'
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert not DST.exists()
assert json.loads((SRC / 'browser-result/artifacts/interaction-proof.json').read_text())['status'] == 'LOAD_VIEWS_INSERT_SAVE_EXECUTED_PENDING_RELOAD'
DST.mkdir()
for source in SRC.iterdir():
    if source.is_file():
        shutil.copy2(source, DST / source.name)
for file in DST.iterdir():
    if file.name != 'manifest.json' and file.suffix in {'.js', '.mjs', '.ts', '.tsx', '.html', '.py', '.json'}:
        file.write_text(file.read_text().replace(str(SRC), str(DST)))
changes = [
    ('reload-check.js', 'for(const id of Object.keys(cfg.assets)){const wrapper=v.groupViews.get(id)?.wrapper;', 'for(const[id,pin]of Object.entries(cfg.assets)){const groupId=pin.placement_id;const wrapper=v.groupViews.get(groupId)?.wrapper;'),
    ('build_packet.py', "placement=plan['rows_only']['scene'][aid]['placements'][0]['transform'])", "placement=plan['rows_only']['scene'][aid]['placements'][0]['transform'],\n                       placement_id=plan['rows_only']['scene'][aid]['placements'][0]['id'])"),
]
for name, old, new in changes:
    file = DST / name
    text = file.read_text()
    assert text.count(old) == 1, name
    file.write_text(text.replace(old, new))
counts = check_packet(DST)
negative = {}
for name in ['check.js', 'reload-check.js']:
    text = (DST / name).read_text()
    assert text.count('v.groupViews.get(groupId)') == 1
    try:
        check_phase(text.replace('v.groupViews.get(groupId)', 'v.groupViews.get(id)'), name)
    except AssertionError as error:
        negative[name] = str(error)
    else:
        raise AssertionError('Identity regression was not rejected: ' + name)
manifest = json.loads((DST / 'manifest.json').read_text())
shared_paths = set(manifest.get('sealed_shared', {}))
pins = {}
for path, digest in manifest['pins'].items():
    if path.startswith(str(SRC) + '/'):
        path = str(DST) + path[len(str(SRC)):]
        digest = sha(path)
    elif path in shared_paths or '/level-editor/app/src/' in path or '/level-editor/shared/src/' in path or Path(path).name in {'vite.config.ts', 'package.json', 'cdp.mjs', 'tsconfig.base.json', 'pnpm-lock.yaml'}:
        continue
    pins[path] = digest
manifest['pins'] = pins
for key in ('source_membership', 'source_directories', 'sealed_shared'):
    manifest.pop(key, None)
for key, value in list(manifest.items()):
    if isinstance(value, str):
        manifest[key] = value.replace(str(SRC), str(DST))
manifest['runtime_sealed'] = False
manifest['status'] = 'PREPARED_NOT_ADMITTED_ROOT_RUNTIME_SEAL_REQUIRED'
manifest['supersedes'] = {'packet': str(SRC), 'reason': 'Finish placement identity correction in reload phase; preserve all existing verification scopes. Initial phase completed106checks; reload failed solely at wrong group ID lookup.'}
receipt = {'status': 'STATIC_IDENTITY_CHECK_PASS_NOT_BROWSER_PROOF', 'phase_lookups': counts, 'negative_controls_rejected': negative, 'patched_files': [x[0] for x in changes], 'recipe_sha256': sha(__file__), 'validator_sha256': sha(Path(__file__).with_name('bank_packet_identity_check.py'))}
receipt['shared_files_resealed_after_exact_own_row_verification'] = sorted(shared_paths)
(DST / 'placement-identity-check.json').write_text(json.dumps(receipt, indent=2) + '\n')
manifest['pins'][str(DST / 'placement-identity-check.json')] = sha(DST / 'placement-identity-check.json')
manifest['pins'][str(Path(__file__).resolve())] = sha(__file__)
manifest['pins'][str(Path(__file__).with_name('bank_packet_identity_check.py').resolve())] = sha(Path(__file__).with_name('bank_packet_identity_check.py'))
(DST / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'packet': str(DST), 'manifest_sha256': sha(DST / 'manifest.json'), **receipt}))

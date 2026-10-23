"""Root-only final sealing of current production source (after installation) before browser admission."""
import argparse
import hashlib
import json
import os
import shutil
from pathlib import Path
parser = argparse.ArgumentParser()
parser.add_argument('packet', type=Path)
parser.add_argument('--root-reviewed', action='store_true', required=True)
args = parser.parse_args()
p = args.packet / 'manifest.json'
m = json.loads(p.read_text())
root = Path(m['root']).resolve()
assert root == Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
assert not (args.packet / 'browser-result').exists(), 'Packet already launched'
assert shutil.disk_usage(args.packet).free >= 10 * 1024**3
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
plan = Path(m['plan'])
assert sha(plan) == m['plan_sha256'], 'Publication plan changed'
for row in json.loads(plan.read_text())['records']:
    if row['kind'] == 'final_retention_index':  # shared additive index; our records must persist
        staged, live = json.loads(Path(row['source']).read_text()), json.loads(Path(row['target']).read_text()); have = {(f['path'], f['sha256']) for f in live['files']}
        assert live.get('archer01_placeholder_state_oct23_update') == staged['archer01_placeholder_state_oct23_update'] and all((f['path'], f['sha256']) in have for f in staged['files']), 'Placeholder retention records missing'
        continue
    assert sha(Path(row['target'])) == row['new_sha256'], 'Install the placeholder publication first: ' + row['target']
for name, expected in m['pins'].items():
    assert sha(Path(name)) == expected, 'Stale prepared/installed input: ' + name
roots = ['level-editor/app/src', 'level-editor/shared/src']
source_pins = {}
for directory in roots:
    for f in sorted((root / directory).rglob('*')):
        if f.is_file() and '.test.' not in f.name:
            source_pins[str(f)] = sha(f)
for rel in ['level-editor/app/vite.config.ts', 'level-editor/app/package.json', 'level-editor/app/tests/cdp.mjs', 'level-editor/tsconfig.base.json', 'pnpm-lock.yaml']:
    f = root / rel
    if f.exists(): source_pins[str(f)] = sha(f)
for name, expected in m['pins'].items():
    if name in source_pins: assert source_pins[name] == expected, name
m['pins'].update(source_pins)
m['source_directories'] = roots
m['source_membership'] = sorted(name for name in source_pins if any(Path(name).is_relative_to(root / d) for d in roots))
m['runtime_sealed'] = True
m['status'] = 'ROOT_SEALED_READY_FOR_SHARED_FIFO_BROWSER_ADMISSION'
for name, expected in m['pins'].items(): assert sha(Path(name)) == expected, name
pending = p.with_suffix('.tmp')
pending.write_text(json.dumps(m, indent=2) + '\n')
os.replace(pending, p)
print(json.dumps({'manifest_sha256': sha(p), 'source_pins': len(source_pins), 'no_browser_launched': True}))

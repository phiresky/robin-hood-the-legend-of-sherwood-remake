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
import importlib.util
sp2 = importlib.util.spec_from_file_location('shared_index_rows', args.packet / 'shared_index_rows.py'); rows_mod = importlib.util.module_from_spec(sp2); sp2.loader.exec_module(rows_mod)
assert sha(args.packet / 'shared_index_rows.py') == m['pins'][str((args.packet / 'shared_index_rows.py').resolve())], 'row verifier changed'
live_index = rows_mod.verify_installed(json.loads(plan.read_text()), 'archer01_placeholder_state_oct23_update')
# The shared index keeps growing with other maps' publications: pin its CURRENT bytes now, at seal time.
cfgp = args.packet / 'config.json'; conf = json.loads(cfgp.read_text()); conf['index_sha256'] = live_index
cfgp.write_text(json.dumps(conf, indent=2) + '\n'); m['pins'][str(cfgp.resolve())] = sha(cfgp); m['index_sha256_sealed'] = live_index
m['expected_install'] = {k: v for k, v in m.get('expected_install', {}).items() if not k.endswith('mission-states/index.json')}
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

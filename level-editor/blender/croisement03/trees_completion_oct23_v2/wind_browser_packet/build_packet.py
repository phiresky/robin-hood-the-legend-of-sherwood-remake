"""Build config.json + manifest.json of the (not launched) post-install wind-binding packet.

python3 -I build_packet.py   (writes only inside this packet)
Pins are the EXPECTED post-install canonical bytes (staged scene/index + the 7 new asset files), so
admit.py --verify-only passes only after the root transaction is installed. Then root runs
seal-runtime.py <packet> --root-reviewed, admit.py --verify-only, admit.py --root-approved-run.
Vite is served with the packet-local vite.nowatch.config.mjs (hmr=false, watch=null).
"""
from pathlib import Path
import hashlib, json
P = Path(__file__).resolve().parent; W = P.parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'); LIB = ROOT / 'level-editor/library'
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert not (P / 'config.json').exists() and not (P / 'manifest.json').exists() and not (P / 'browser-result').exists()
plan = json.loads((W / 'root-transaction-oct23-v1/plan.json').read_text())
validation = json.loads((W / 'private-validation.json').read_text())
scene = json.loads((W / 'stage/croisement03.rhlos-map.json').read_text())
assets = {}
for row in validation['rows']:
    ref = next(r for r in scene['assetSources'] if r['id'] == row['id'])
    d = json.loads((W.parent / 'wind/scenery-library' / ref['descriptor']).read_text()); a = d['gameplay']['animations'][0]
    assets[row['id']] = dict(model=ref['model'], model_sha256=ref['model_sha256'], descriptor=ref['descriptor'], descriptor_sha256=ref['descriptor_sha256'],
                             transform=row['transform'], animation_id=a['id'], profile=a['profile'], anchor=a['anchor'])
config = dict(library=str(LIB), map_sha256=sha(W / 'stage/croisement03.rhlos-map.json'), catalog_sha256=sha(W / 'stage/index.json'),
              expected_counts=dict(groups=validation['staged']['groups'], objects=validation['staged']['objects']), assets=assets)
(P / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
pins = {r['target']: r['new_sha256'] for r in plan['records'] if r['target'].startswith(str(LIB))}
for name in ['index.html', 'editor.tsx', 'observe-library.js', 'check.js', 'run.mjs', 'admit.py', 'protocol.py', 'seal-runtime.py', 'config.json', 'build_packet.py', 'vite.nowatch.config.mjs']:
    pins[str(P / name)] = sha(P / name)
manifest = dict(status='PREPARED_NOT_LAUNCHED_REQUIRES_INSTALL_AND_ROOT_SEAL', root=str(ROOT), library=str(LIB),
                pool=str(ROOT / 'level-editor/work/needs-review/lincoln-refinement/render-slots'), port=5874, profile_parent=str(ROOT / '.cache'), pins=pins,
                vite_config=str(P / 'vite.nowatch.config.mjs'), plan_sha256=sha(W / 'root-transaction-oct23-v1/plan.json'),
                chromium_flags_added=['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
                stage_budget_seconds=900,
                scope=('Normal editor (div#root.app.editor-app, non-watching Vite) opens croisement03 after install; bounded canvas; the 7 bindings carry their '
                       'stored pins, group-mode part ids and placements; live scenery effects load frames with no clock error; Arbre06 precedent unchanged; '
                       'one native-camera capture per binding. No insertion, save, reload or mission-phase claim.'),
                environment_note='Chromium under srt needs allowAllUnixSockets and a short TMPDIR (e.g. /tmp/claude/ct).')
(P / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps(dict(config_sha256=sha(P / 'config.json'), manifest_sha256=sha(P / 'manifest.json'), pins=len(pins), counts=config['expected_counts'])))

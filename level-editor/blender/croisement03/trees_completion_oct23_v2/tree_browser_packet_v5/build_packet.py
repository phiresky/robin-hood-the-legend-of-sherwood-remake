"""Build config.json + manifest.json of the frozen (not launched) post-install Tree02-09 packet (v8 conventions).

python3 -I build_packet.py   (writes only inside this packet)
Pins = the EXPECTED post-install library bytes from the plan + packet files; admit.py additionally requires every
plan record target to carry its new_sha256 (installation first). Root then: seal-runtime.py <packet> --root-reviewed,
admit.py --verify-only, admit.py --root-approved-run (4 slots + browser.lock). Vite: packet-local non-watching config.
"""
from pathlib import Path
import hashlib, json, struct
P = Path(__file__).resolve().parent; W = P.parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood'); LIB = ROOT / 'level-editor/library'
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def triangles(path):
    raw = Path(path).read_bytes(); n = struct.unpack_from('<I', raw, 12)[0]; d = json.loads(raw[20:20 + n]); seen = set()
    def visit(i):
        if i not in seen:
            seen.add(i)
            for c in d['nodes'][i].get('children', []): visit(c)
    for i in d['scenes'][d.get('scene', 0)]['nodes']: visit(i)
    return sum((d['accessors'][p['indices']]['count'] if 'indices' in p else d['accessors'][p['attributes']['POSITION']]['count']) // 3
               for i in seen if 'mesh' in d['nodes'][i] for p in d['meshes'][d['nodes'][i]['mesh']]['primitives'])
assert not (P / 'config.json').exists() and not (P / 'manifest.json').exists() and not (P / 'browser-result').exists()
# v2: rebased on the live retention manifest after the mounds publication
plan_path = W / 'root-transaction-oct23-v2/plan.json'; plan = json.loads(plan_path.read_text())
scene = json.loads((W / 'stage-v2/croisement03.rhlos-map.json').read_text()); pv = json.loads((W / 'private-validation-v2.json').read_text())
sa = W.parent / 'integration/stage-v3/map-assets'
assets = {}
for aid in plan['asset_ids']:
    ref = next(r for r in scene['assetSources'] if r['id'] == aid); d = json.loads((sa / ref['descriptor']).read_text())
    assets[aid] = dict(model=ref['model'], model_sha256=ref['model_sha256'], descriptor=ref['descriptor'], descriptor_sha256=ref['descriptor_sha256'],
                       parts=[p['node'] for p in d['parts']], collision=d['gameplay']['collision'], triangles=triangles(sa / ref['model']),
                       placement=next(p for p in scene['placements'] if p['assets'] == [aid])['transform'])
g12 = next(r for r in scene['assetSources'] if r['id'] == 'croisement03-group-012')
config = dict(library=str(LIB), map_sha256=sha(W / 'stage-v2/croisement03.rhlos-map.json'), catalog_sha256=sha(LIB / '3d-assets/index.json'),
              expected_counts=dict(groups=pv['staged']['groups'], objects=pv['staged']['objects']), assets=assets, retired=plan['retired_native_assets'],
              group012={k: g12[k] for k in ('id', 'model', 'model_sha256', 'descriptor', 'descriptor_sha256')},
              canopy=sorted(r['id'] for r in scene['assetSources'] if r['id'].startswith('croisement03-native-arbre')),
              insertions=[dict(asset='croisement03-tree-06', x=1600)], stage_placement_ids=[p['id'] for p in scene['placements']])
(P / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
pins = {r['target']: r['new_sha256'] for r in plan['records'] if r['target'].startswith(str(LIB)) and r['kind'] != 'asset_index'}
# v5: the shared index gained unrelated rows after install (C1 native canopy publication). Pin the CURRENT bytes after
# proving every planned tree row is present and identical; admit/seal re-check the rows.
staged_rows = {a['id']: a for a in json.loads((W / 'stage-v2/index.json').read_text())['assets'] if a['id'] in plan['asset_ids']}
live_rows = {a['id']: a for a in json.loads((LIB / '3d-assets/index.json').read_text())['assets'] if a['id'] in plan['asset_ids']}
assert len(staged_rows) == 8 and staged_rows == live_rows, 'Installed tree index rows differ from the plan'
pins[str(LIB / '3d-assets/index.json')] = sha(LIB / '3d-assets/index.json')
for name in ['index.html', 'editor.tsx', 'observe-library.js', 'check.js', 'reload-check.js', 'run.mjs', 'admit.py', 'protocol.py', 'seal-runtime.py', 'config.json', 'build_packet.py', 'vite.nowatch.config.mjs']:
    pins[str(P / name)] = sha(P / name)
manifest = dict(status='PREPARED_NOT_LAUNCHED_REQUIRES_INSTALL_AND_ROOT_SEAL', root=str(ROOT), library=str(LIB),
    pool=str(ROOT / 'level-editor/work/needs-review/lincoln-refinement/render-slots'), port=5876, profile_parent=str(ROOT / '.cache'),
    plan=str(plan_path), plan_sha256=sha(plan_path), pins=pins, tree_rows=plan['asset_ids'], vite_config=str(P / 'vite.nowatch.config.mjs'),
    chromium_flags=['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
    prerequisites=['tree-publication root-transaction-oct23-v2 installed (execute_transaction.py --transaction=root-transaction-oct23-v2 --apply --root-reviewed --readers-quiescent)'],
    supersedes={'browser-packet-v1': 'pinned to root-transaction-oct23-v1, stale after the mounds retention update', 'browser-packet-v4': 'reload reopened the library map instead of the saved (Modified) OPFS document; index pin was whole-file and the shared index has since gained C1 rows'},
    limits=['NOT RUN. Root-only: seal-runtime.py <packet> --root-reviewed, admit.py --verify-only, then --root-approved-run (4 slots + browser.lock).',
            'Vite with the packet-local non-watching config via --config; anti-throttling Chromium flags; 900 s stage budget; disposable profile/OPFS.',
            'Close-ups are for visual review; runtime crown = native canopy sprites (policy W); no mission-phase claim.'],
    scope=('Normal editor (div#root.app.editor-app) opens croisement03 after install: counts 88/138, 13 baseline groups retired, group 012 kept, 8 canopy bindings '
           'placed, 8 tree pins/descriptors/parts/triangles, UI group+part selection, two close-ups per tree, only installed bytes fetched; then one palette '
           'insertion (tree06 at x=1600), Save to OPFS with stored-document checks, page reload, exact document equality and a close-up per tree again.'),
    modeled_on=['/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/york-five-approved-stage-oct20/level-editor/work/active/york/fog-completion-oct22-v1/fog-runtime-patch-v1/browser-packet-v8',
                '/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/.worktrees/c3-recovery-oct19/level-editor/work/active/croisement03/recovery-oct12-v1/trio-live-editor-packet-v5 (save/reload)'],
    environment_note='Chromium under srt needs allowAllUnixSockets and a short TMPDIR (e.g. /tmp/claude/ct).')
(P / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps(dict(config_sha256=sha(P / 'config.json'), manifest_sha256=sha(P / 'manifest.json'), pins=len(pins), counts=config['expected_counts'],
                      triangles={k: v['triangles'] for k, v in assets.items()})))

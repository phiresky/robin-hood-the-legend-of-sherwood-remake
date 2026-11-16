"""Build config.json + manifest.json of the (not launched) Tree25 normal-editor load packet.

python3 -I build_packet.py [--rebuild]   (writes only inside this packet)
Tree25 is already installed; pins are the CURRENT canonical bytes (model, descriptor, map, index).
Other sessions rewrite library/3d-assets/index.json: if admit.py --verify-only fails on the index
pin, re-run with --rebuild immediately before root sealing (records the previous pins in
rebuild-history.json). Expected group/object counts come from the accepted wood-owners
browser-packet-v4 run on the SAME map bytes; the build refuses if the map changed since.
Root then runs seal-runtime.py <packet> --root-reviewed, admit.py --verify-only, admit.py --root-approved-run.
Vite is served with the packet-local vite.nowatch.config.mjs (hmr=false, watch=null).
"""
from pathlib import Path
import hashlib
import json
import struct
import sys

P = Path(__file__).resolve().parent
ROOT = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
LIB = ROOT / 'level-editor/library'
AID = 'croisement03-tree-25'
COUNTS_SOURCE = ROOT / '.worktrees/c3-recovery-oct19/level-editor/work/active/croisement03/recovery-oct12-v1/wood-owners-publication-oct21-v1/browser-packet-v4'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def triangles(path):
    raw = Path(path).read_bytes()
    n = struct.unpack_from('<I', raw, 12)[0]
    d = json.loads(raw[20:20 + n])
    seen = set()

    def visit(i):
        if i not in seen:
            seen.add(i)
            for c in d['nodes'][i].get('children', []):
                visit(c)
    for i in d['scenes'][d.get('scene', 0)]['nodes']:
        visit(i)
    total = 0
    for i in seen:
        if 'mesh' in d['nodes'][i]:
            for prim in d['meshes'][d['nodes'][i]['mesh']]['primitives']:
                total += (d['accessors'][prim['indices']]['count'] if 'indices' in prim
                          else d['accessors'][prim['attributes']['POSITION']]['count']) // 3
    return total


rebuild = '--rebuild' in sys.argv
assert not (P / 'browser-result').exists(), 'Packet already launched'
if not rebuild:
    assert not (P / 'config.json').exists() and not (P / 'manifest.json').exists()
else:
    old = json.loads((P / 'manifest.json').read_text())
    assert not old.get('runtime_sealed'), 'Sealed packet: build a new packet version instead'
    hist = P / 'rebuild-history.json'
    h = json.loads(hist.read_text()) if hist.exists() else []
    h.append({'previous_manifest_sha256': sha(P / 'manifest.json'), 'previous_config_sha256': sha(P / 'config.json')})
    hist.write_text(json.dumps(h, indent=2) + '\n')
counts_cfg = json.loads((COUNTS_SOURCE / 'config.json').read_text())
counts_result = COUNTS_SOURCE / 'browser-result/artifacts/proof.json'
assert json.loads(counts_result.read_text())['status'].startswith('PASS'), 'Counts source run did not pass'
map_path = LIB / 'scenes/croisement03.rhlos-map.json'
assert sha(map_path) == counts_cfg['map_sha256'], 'Map changed since the accepted counts source; derive counts again'
scene = json.loads(map_path.read_text())
model = LIB / '3d-assets/croisement03' / AID / 'model.glb'
desc_path = LIB / '3d-assets/croisement03' / AID / 'asset.json'
assert sha(model) == '834dd8a2b112e377dca92fdd804a480fddedf73a0dbf6304a026e678a79b336f'
descriptor = json.loads(desc_path.read_text())
ref = next(r for r in scene['assetSources'] if r['id'] == AID)
placement = next(p for p in scene['placements'] if AID in p.get('assets', []))
assets = {AID: {'model': ref['model'], 'model_sha256': ref['model_sha256'], 'descriptor': ref['descriptor'],
                'descriptor_sha256': ref['descriptor_sha256'], 'group': placement['id'], 'placement': placement['transform'],
                'parts': [part['node'] for part in descriptor['parts']], 'triangles': triangles(model),
                'collision': descriptor['gameplay']['collision'], 'sight_order': descriptor['gameplay'].get('sightOrder'),
                'movement_clearances': len(descriptor['gameplay'].get('movementClearances', []))}}
assert ref['model_sha256'] == sha(model) and ref['descriptor_sha256'] == sha(desc_path)
config = {'library': str(LIB), 'map_sha256': sha(map_path), 'catalog_sha256': sha(LIB / '3d-assets/index.json'),
          'expected_counts': counts_cfg['expected_counts'], 'counts_source': str(COUNTS_SOURCE / 'config.json'),
          'assets': assets}
(P / 'config.json').write_text(json.dumps(config, indent=2) + '\n')
pins = {str(map_path): config['map_sha256'], str(LIB / '3d-assets/index.json'): config['catalog_sha256'],
        str(model): sha(model), str(desc_path): sha(desc_path)}
for name in ['index.html', 'editor.tsx', 'observe-library.js', 'check.js', 'run.mjs', 'admit.py', 'protocol.py',
             'seal-runtime.py', 'config.json', 'build_packet.py', 'vite.nowatch.config.mjs']:
    pins[str(P / name)] = sha(P / name)
manifest = {'status': 'PREPARED_NOT_LAUNCHED_REQUIRES_ROOT_SEAL', 'root': str(ROOT), 'library': str(LIB),
            'pool': str(ROOT / 'level-editor/work/needs-review/lincoln-refinement/render-slots'), 'port': 5873,
            'profile_parent': str(ROOT / '.cache'), 'pins': pins,
            'vite_config': str(P / 'vite.nowatch.config.mjs'),
            'chromium_flags_added': ['--disable-background-timer-throttling', '--disable-renderer-backgrounding',
                                     '--disable-backgrounding-occluded-windows'],
            'stage_budget_seconds': 900,
            'scope': ('Normal editor (div#root.app.editor-app) opens croisement03 with the non-watching Vite config; bounded canvas; '
                      'Tree25 carries its installed stored pins; descriptor parts/gameplay; exact installed triangle count; group and '
                      'part selected via the UI; three captures; every fetched Tree25 byte is an installed pin. No insertion, save, '
                      'reload, wind or gameplay-parity claim.'),
            'environment_note': 'Chromium under srt needs allowAllUnixSockets and a short TMPDIR (e.g. /tmp/claude/ct).'}
(P / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(json.dumps({'config_sha256': sha(P / 'config.json'), 'manifest_sha256': sha(P / 'manifest.json'), 'pins': len(pins),
                  'triangles': assets[AID]['triangles']}))

"""Prepare a root-only normal-editor packet; never reads the canonical checkout."""
import hashlib
import json
import shutil
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
A = ROOT / 'level-editor/work/active/croisement03'
B = A / 'recovery-oct12-v1'
OUT = B / 'trio-live-editor-packet-v2'
CANONICAL = Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood')
T = B / 'root-current-clock-source-transfer-oct20-v1/level-editor/library'
F = B / 'root-trio-live-fixture-transfer-oct20-v1/level-editor/work/active/croisement03/restart2/combined-trio-editor-interaction-browser-v1'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert not OUT.exists()
OUT.mkdir()
scene_path = T / 'scenes/croisement03.rhlos-map.json'
scene = json.loads(scene_path.read_text())
lookup = {}
for folder in [T, A / 'root-canonical-transfer-oct20-v1', A / 'canonical-scope-input-oct19-v1', B / 'tree18-approved-seven-loops-v4/library']:
    for file in folder.rglob('asset.json'):
        lookup[sha(file)] = file
for ref in scene['assetSources']:
    assert ref['descriptor_sha256'] in lookup, ref['id']
counts = dict(groups=len(scene['placements']), objects=sum(len(json.loads(lookup[r['descriptor_sha256']].read_text())['parts']) for r in scene['assetSources']))
ids = {'croisement03-tree-12','croisement03-tree-13','croisement03-tree-14','croisement03-terrain','croisement03-native-arbre06'}
assets = {r['id']:r for r in scene['assetSources'] + scene['sceneAssets'] if r['id'] in ids}
assert set(assets) == ids
parts = {}
pins = {str(CANONICAL / 'level-editor/library/scenes/croisement03.rhlos-map.json'): sha(scene_path)}
for identity, ref in assets.items():
    descriptor = json.loads((T / ref['descriptor']).read_text())
    assert sha(T / ref['descriptor']) == ref['descriptor_sha256']
    parts[identity] = [p['node'] for p in descriptor['parts']]
    ref['resources'] = descriptor.get('resources', [])
    ref['model_scene'] = descriptor.get('model_scene', 'default')
    for name in ['model','descriptor']:
        pins[str(CANONICAL / 'level-editor/library' / ref[name])] = ref[name + '_sha256']
    for resource in ref['resources']:
        pins[str(CANONICAL / 'level-editor/library' / resource['path'])] = resource['sha256']
entries = json.loads((B / 'tree18-approved-seven-loops-v4/entries.json').read_text())
config = dict(projectionModule='/@fs'+str(CANONICAL / 'level-editor/app/src/projection-library.ts'), library=str(CANONICAL / 'level-editor/library'), stage_map=scene, map_sha256=sha(scene_path), assets=assets, parts=parts, expected_counts=counts, catalog_sha256=None, entries=entries, insertions=[dict(asset=f'croisement03-tree-{n}', x=1600+i*260) for i,n in enumerate([12,13,14])] + [dict(asset='croisement03-native-arbre06', x=2380)])
for entry in entries:
    for name in ['contract','level_data','mission_data']:
        pins[str(CANONICAL / 'level-editor/library' / entry[name]['path'])] = entry[name]['sha256']
(OUT / 'config.json').write_text(json.dumps(config,indent=2)+'\n')
shutil.copyfile(F / 'editor.tsx', OUT / 'editor.tsx')
shutil.copyfile(F / 'observe-library.js', OUT / 'observe-library.js')
check = (F / 'check-v6.js').read_text().replace('initial.groups.length===86&&initial.objects.length===127', 'initial.groups.length===cfg.expected_counts.groups&&initial.objects.length===cfg.expected_counts.objects')
assert 'initial.groups.length===86' not in check
(OUT / 'check.js').write_text(check)
shutil.copyfile(ROOT / 'level-editor/blender/croisement03/restart2_trio_editor_reload.js', OUT / 'reload-check.js')
shutil.copyfile(ROOT / 'level-editor/blender/croisement03/trio_automatic_clock_acceptance.ts', OUT / 'automatic-clock-acceptance.ts')
shutil.copyfile(ROOT / 'level-editor/blender/croisement03/run_trio_live_editor.mjs', OUT / 'run.mjs')
# The acceptance helper only imports a type; point it at the current production file for clarity.
p = OUT / 'automatic-clock-acceptance.ts'
p.write_text(p.read_text().replace("'../../app/src/editor-viewport.ts'", repr('/@fs'+str(CANONICAL/'level-editor/app/src/editor-viewport.ts'))))
(OUT / 'automatic-clock-check.js').write_text('''(async () => {
 const cfg=window.c3InteractionConfig;
 const digest=async bytes=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(n=>n.toString(16).padStart(2,'0')).join('');
 const checked=async ref=>{const response=await fetch('/library/'+ref.path);if(!response.ok)throw Error(ref.path);const bytes=await response.arrayBuffer();if(await digest(bytes)!==ref.sha256)throw Error('Installed pin changed '+ref.path);return JSON.parse(new TextDecoder().decode(bytes));};
 const response=await fetch('/library/mission-states/index.json');if(!response.ok)throw Error('Mission index unavailable');const index=await response.json();
 const cases=[];
 for(const expected of cfg.entries){const found=index.entries.filter(row=>row.id===expected.id);if(found.length!==1)throw Error('Ambiguous/missing installed mission');const entry=found[0];for(const key of ['contract','level_data','mission_data'])if(entry[key].path!==expected[key].path||entry[key].sha256!==expected[key].sha256)throw Error('Installed mission binding changed');cases.push({mission:entry.mission,contract:await checked(entry.contract),source:{name:entry.mission,data:await checked(entry.mission_data),level:await checked(entry.level_data),camera:{kind:'oblique-orthographic',elevation_deg:35}}});}
 const {checkInstalledTrioAutomaticClocks}=await import('''+json.dumps('/@fs/'+str(OUT/'automatic-clock-acceptance.ts'))+''');
 return await checkInstalledTrioAutomaticClocks(window.reviewViewport,window.reviewLibrary,cases,cfg.assets['croisement03-native-arbre06'].descriptor_sha256);
})()\n''')
(OUT / 'index.html').write_text('<!doctype html><html><head><meta charset="utf-8"></head><body><div id="result">STARTING</div><div id="root"></div><script src="./observe-library.js"></script><script type="module" src="./editor.tsx"></script></body></html>\n')
previous = B / 'tree18-live-browser-packet-v1'
shutil.copyfile(previous / 'protocol.py', OUT / 'protocol.py')
admit = (previous / 'admit.py').read_text().replace("def verify():\n", "def verify():\n assert cfg.get('runtime_sealed') is True, 'Root must seal current runtime after reviewing/applying code patch'\n").replace('PASS_FROZEN_TREE18_PACKET_NO_BROWSER','PASS_FROZEN_TRIO_PACKET_NO_BROWSER')
admit = admit.replace(" for p,h in cfg['pins'].items():", " if cfg.get('source_membership'):\n  members = sorted(str(p) for d in cfg['source_directories'] for p in (ROOT/d).rglob('*') if p.is_file() and '.test.' not in p.name)\n  assert members == cfg['source_membership'], 'Runtime source membership changed'\n for p,h in cfg['pins'].items():")
(OUT / 'admit.py').write_text(admit)
shutil.copyfile(ROOT / 'level-editor/blender/croisement03/seal_trio_live_runtime.py', OUT / 'seal-runtime.py')
manifest = json.loads((previous / 'manifest.json').read_text())
manifest.update(root=str(CANONICAL),library=str(CANONICAL/'level-editor/library'),port=5831,pins=pins,runtime_sealed=False,status='PREPARED_NOT_ADMITTED_ROOT_RUNTIME_SEAL_REQUIRED',scope='Installed trio normal editor interactions plus production automatic source clock setup across seven missions; no fixture clock binding, no whole-map claim.')
# Runtime admission must require the reviewed patch, not silently accept an older implementation.
patch = json.loads((B / 'trio-automatic-clock-code-patch-v3/publication-plan.json').read_text())
for row in patch['files']:
    manifest['pins'][str(CANONICAL / row['target'])] = row['after']
for file in OUT.iterdir():
    if file.is_file(): manifest['pins'][str(file)] = sha(file)
(OUT / 'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(dict(packet=str(OUT),counts=counts,bytes=sum(p.stat().st_size for p in OUT.iterdir() if p.is_file()),status='PREPARED_NOT_EXECUTED'))

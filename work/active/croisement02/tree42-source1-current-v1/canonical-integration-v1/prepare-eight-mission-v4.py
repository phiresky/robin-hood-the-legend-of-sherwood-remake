from pathlib import Path
import json,hashlib,shutil
R=Path.cwd();I=Path(__file__).resolve().parent;O=I/'eight-mission-browser-v4';O.mkdir(exist_ok=False);inputs=I/'publication-v3/root-browser-input-v1';assert(inputs/'report.json').is_file();shutil.copytree(inputs,O/'root-input',ignore=shutil.ignore_patterns('3d-assets-index.json'));runtime=json.loads((inputs/'runtime.json').read_text())['root']
for source,dest in [(I/'eight-mission-run-v4.mjs','run.mjs'),(I/'eight-mission-check-v3.js','check.js'),(I/'publication-v3/eight-mission-config-v1.json','config.json'),(I/'packed-gpu-proof-v3/admit.py','admit.py'),(I/'packed-gpu-proof-v3/shared_admission.py','shared_admission.py')]:shutil.copyfile(source,O/dest)
s=(I.parent.parent/'tree42-native-package-v1/runner-input/editor.tsx').read_text().replace('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/',runtime+'/');(O/'editor.tsx').write_text(s)
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
# Pin binary runtime assets too; Vite keeps its normal URL/binary loaders.
rt=json.loads((O/'root-input/runtime.json').read_text())
for folder in ['level-editor/app/src','level-editor/shared/src','wasm-www/src']:
 for p in (Path(runtime)/folder).rglob('*'):
  if p.is_file():rt['source'][str(p.relative_to(runtime))]=h(p)
(O/'root-input/runtime.json').write_text(json.dumps(rt,indent=2)+'\n')
# Serve a scoped map catalog, retaining the full guarded publication index separately.
mapdoc=json.loads((I/'publication-v3/library/scenes/croisement02.rhlos-map.json').read_text());ids={e['id']for e in mapdoc['assetSources']};assets=[];chunk=None
with (inputs/'3d-assets-index.json').open() as f:
 for line in f:
  if line=='    {\n':chunk=[line]
  elif chunk is not None:
   chunk.append(line)
   if line in ['    },\n','    }\n']:
    row=json.loads(''.join(chunk).rstrip().rstrip(','));chunk=None
    if row['id']in ids:assets.append(row)
assert {a['id']for a in assets}==ids
scoped=O/'scoped-map-index.json';scoped.write_text(json.dumps({'version':1,'assets':assets},indent=2)+'\n')
deps=json.loads((O/'root-input/dependencies.json').read_text());deps['3d-assets/index.json']={'path':str(scoped),'sha256':h(scoped)};(O/'root-input/dependencies.json').write_text(json.dumps(deps,indent=2)+'\n')
(O/'scope.json').write_text(json.dumps({'map':'Croisement02','catalog_assets':len(assets),'full_publication_index_preserved':str(inputs/'3d-assets-index.json'),'runtime_binary_assets_pinned':True},indent=2)+'\n')
pins={str(p.relative_to(O)):h(p)for p in O.rglob('*')if p.is_file()};(O/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(O/'admit.py')

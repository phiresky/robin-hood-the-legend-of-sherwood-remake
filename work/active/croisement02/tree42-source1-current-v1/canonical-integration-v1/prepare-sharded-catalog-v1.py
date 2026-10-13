from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent;O=I/'browser-catalog-shards-v1';O.mkdir(exist_ok=False);S=I/'eight-mission-browser-v9';deps=json.loads((S/'root-input/dependencies.json').read_text());src=deps['3d-assets/index.json'];raw=Path(src['path']).read_bytes();h=lambda b:hashlib.sha256(b).hexdigest();assert h(raw)==src['sha256'];catalog=json.loads(raw);del raw
routes={};shards=[];asset_pins=[]
# Preserve every asset and descriptor; use the production hashed shard protocol.
for asset in catalog['assets']:
 raw=json.dumps({'version':catalog['version'],'assets':[asset]},separators=(',',':')).encode();digest=h(raw);p=O/f'catalog-{digest}.json';p.write_bytes(raw);key='3d-assets/'+p.name;routes[key]={'path':str(p),'sha256':digest};shards.append({'path':key,'sha256':digest});asset_pins.append({'sha256':h(json.dumps(asset,sort_keys=True,separators=(',',':')).encode()),'bytes':len(raw)})
header={k:v for k,v in catalog.items()if k!='assets'};header['assets']=[];header['asset_shards']=shards;raw=json.dumps(header,separators=(',',':')).encode();p=O/'index.json';p.write_bytes(raw);routes['3d-assets/index.json']={'path':str(p),'sha256':h(raw)}
for i,shard in enumerate(shards):
 restored=json.loads(Path(routes[shard['path']]['path']).read_bytes());assert restored['assets'][0]==catalog['assets'][i]
assert {k:v for k,v in header.items()if k not in ['assets','asset_shards']}=={k:v for k,v in catalog.items()if k!='assets'}
(O/'verification.json').write_text(json.dumps({'status':'PASS_EXACT_ALL_ASSETS_AND_HEADER_AFTER_SHARD_REASSEMBLY','source':src,'asset_count':len(asset_pins),'maximum_shard_bytes':max(x['bytes']for x in asset_pins),'assets':asset_pins},indent=2)+'\n')
for source,dest in [('eight-mission-browser-v9','eight-mission-browser-v10'),('library-browser-v6','library-browser-v7')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 d=json.loads((D/'root-input/dependencies.json').read_text());d.update(routes);(D/'root-input/dependencies.json').write_text(json.dumps(d,indent=2)+'\n')
 pins={str(p.relative_to(D)):h(p.read_bytes())for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')
print('PASS',len(asset_pins),max(x['bytes']for x in asset_pins))

"""Root-run read-only library closure; writes only private Tree42 browser inputs."""
from pathlib import Path
import argparse,json,hashlib,copy
p=argparse.ArgumentParser();p.add_argument('--library',type=Path,required=True);p.add_argument('--runtime-root',type=Path,required=True);a=p.parse_args();C=a.library.resolve(strict=True);I=Path(__file__).resolve().parent;S=I.parent/'canonical-snapshot-v88/library';L=I/'publication-v3/library';O=I/'publication-v3/root-browser-input-v1';O.mkdir(exist_ok=False)
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2)+'\n')
# Refresh only the Tree42 row against the new catalog, never replace other assets.
cur=json.loads((C/'3d-assets/index.json').read_text());before=h(C/'3d-assets/index.json');baseline=json.loads((S/'3d-assets/index.json').read_text());old=next(e for e in baseline['assets']if e['id']=='croisement02-tree-42');matches=[e for e in cur['assets']if e['id']=='croisement02-tree-42'];assert len(matches)==1 and matches[0]==old,'Tree42 canonical catalog row drift'
e=matches[0];e['editor']=json.loads((L/'3d-assets/croisement02/croisement02-tree-42/asset.json').read_text());e['descriptor_sha256']=h(L/'3d-assets/croisement02/croisement02-tree-42/asset.json');save(O/'3d-assets-index.json',cur)
overrides={};guards={}
for p in sorted(L.rglob('*')):
 if not p.is_file():continue
 rel=str(p.relative_to(L));target=C/rel
 if rel=='3d-assets/index.json':p=O/'3d-assets-index.json'
 overrides['/library/'+rel]={'path':str(p),'sha256':h(p)};guards[rel]=h(target)if target.is_file()else None
# The frozen canonical target guards must still hold for all non-index originals.
plan=json.loads((I/'publication-v3/plan.json').read_text())
for row in plan['changes']:assert guards[row['path']]==row['before_sha256'],row['path']
assert guards['mission-states/index.json']==h(S/'mission-states/index.json')
assert guards['scenes/croisement02.rhlos-map.json']==h(S/'scenes/croisement02.rhlos-map.json')
pins={};queue=[]
def add(rel,expected=None):
 rel=str(rel);assert not rel.startswith('/') and '..'not in Path(rel).parts
 if rel in pins:
  if expected:assert pins[rel]['sha256']==expected,(rel,expected)
  return
 ov=overrides.get('/library/'+rel);p=Path(ov['path'])if ov else C/rel;assert p.is_file(),rel;actual=h(p)
 if expected:assert actual==expected,(rel,expected,actual)
 pins[rel]={'path':str(p),'sha256':actual}
 if p.suffix=='.json' and not rel.startswith('game-data/'):queue.append((rel,json.loads(p.read_text())))
save(O/'scenes-index.json',['croisement02.rhlos-map.json']);overrides['/library/scenes/index.json']={'path':str(O/'scenes-index.json'),'sha256':h(O/'scenes-index.json')}
add('scenes/index.json');add('3d-assets/index.json');add('mission-states/index.json');add('scenes/croisement02.rhlos-map.json')
add('game-data/index.json')
for rel in json.loads((C/'game-data/index.json').read_text())['files']:add('game-data/'+rel)

# Exact map assets and matching mission contracts/data only. Full indexes are served but not traversed indiscriminately.
mapdoc=json.loads((L/'scenes/croisement02.rhlos-map.json').read_text());ids={e['id']for e in mapdoc['assetSources']}
for e in cur['assets']:
 if e['id']not in ids:continue
 for k in ['model','lossy_model','preview_model','descriptor']:
  if e.get(k):add('3d-assets/'+e[k],e.get(k+'_sha256'))
entries=json.loads((L/'mission-states/index.json').read_text())['entries'];missions=[]
for e in entries:
 if not e['id'].startswith('reviewed-tree42-motion-'):continue
 missions.append(e['mission'])
 for k in ['contract','mission_data','level_data']:add(e[k]['path'],e[k]['sha256'])
# All explicitly pinned resources referenced by those descriptors/contracts.
def visit(x):
 if isinstance(x,dict):
  if isinstance(x.get('path'),str)and x.get('sha256')and x['path'].startswith(('mission-states/','3d-assets/')):add(x['path'],x['sha256'])
  if isinstance(x.get('model'),str)and x.get('model_sha256')and x['model'].startswith(('mission-states/','3d-assets/')):add(x['model'],x['model_sha256'])
  for v in x.values():visit(v)
 elif isinstance(x,list):
  for v in x:visit(v)
while queue:
 rel,x=queue.pop()
 if rel in ['3d-assets/index.json','mission-states/index.json','scenes/croisement02.rhlos-map.json']:continue
 visit(x)
# Embedded/external GLB buffers referenced by selected static assets.
import struct
for rel,row in list(pins.items()):
 if not rel.endswith('.glb'):continue
 raw=Path(row['path']).read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n])
 for item in g.get('buffers',[])+g.get('images',[]):
  uri=item.get('uri')
  if uri and not uri.startswith('data:'):
   pp=(C/Path(rel).parent/uri).resolve();assert pp.is_relative_to(C);add(str(pp.relative_to(C)))
runtime=a.runtime_root.resolve(strict=True);assert (runtime/'AGENTS.md').is_file();source={}
for folder in ['level-editor/app/src','level-editor/shared/src','wasm-www/src']:
 for pp in (runtime/folder).rglob('*'):
  if pp.is_file()and pp.suffix in ['.ts','.tsx','.js','.mjs','.css','.json']:source[str(pp.relative_to(runtime))]=h(pp)
save(O/'runtime.json',{'root':str(runtime),'source':source})
save(O/'overrides.json',overrides);save(O/'dependencies.json',pins);save(O/'before-guards.json',guards);save(O/'report.json',{'status':'ROOT_READ_ONLY_DEPENDENCIES_FROZEN','missions':sorted(missions),'dependency_count':len(pins),'override_count':len(overrides),'current_catalog_sha256':before,'staged_catalog_sha256':h(O/'3d-assets-index.json'),'canonical_writes':False});print(O/'report.json')

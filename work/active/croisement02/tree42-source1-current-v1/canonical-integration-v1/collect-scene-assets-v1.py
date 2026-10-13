"""Root-only additive read-only sceneAssets closure; no canonical mutations."""
from pathlib import Path
import json,hashlib,struct,shutil,sys
I=Path(__file__).resolve().parent;C=Path(sys.argv[1]).resolve();extra={};queue=[];h=lambda b:hashlib.sha256(b).hexdigest();doc=json.loads((I/'publication-v3/library/scenes/croisement02.rhlos-map.json').read_text())
def add(rel,expected=None):
 if rel in extra:return
 p=(C/rel).resolve();assert p.is_relative_to(C)and p.is_file(),rel;b=p.read_bytes();digest=h(b)
 if expected:assert digest==expected,(rel,expected,digest)
 extra[rel]={'path':str(p),'sha256':digest};queue.append((rel,b))
for entry in doc.get('sceneAssets',[]):
 for key in ['model','descriptor']:
  if entry.get(key):add(entry[key],entry.get(key+'_sha256'))
while queue:
 rel,b=queue.pop()
 if rel.endswith('.glb'):
  n=struct.unpack_from('<I',b,12)[0];g=json.loads(b[20:20+n])
  for item in g.get('buffers',[])+g.get('images',[]):
   uri=item.get('uri')
   if uri and not uri.startswith('data:'):add(str(Path(rel).parent/uri))
 if rel.endswith('.json'):
  obj=json.loads(b)
  def visit(x):
   if isinstance(x,dict):
    if isinstance(x.get('path'),str)and x.get('sha256'):
     path=x['path'];add(path if path.startswith(('3d-assets/','mission-states/'))else str(Path(rel).parent/path),x['sha256'])
    for v in x.values():visit(v)
   elif isinstance(x,list):
    for v in x:visit(v)
  visit(obj)
for source,dest in [('eight-mission-browser-v11','eight-mission-browser-v12'),('library-browser-v8','library-browser-v9')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 d=json.loads((D/'root-input/dependencies.json').read_text());d.update(extra);(D/'root-input/dependencies.json').write_text(json.dumps(d,indent=2)+'\n');(D/'scene-asset-closure.json').write_text(json.dumps({'status':'PINNED_SCENE_ASSETS','resources':extra},indent=2)+'\n')
 pins={str(p.relative_to(D)):h(p.read_bytes())for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')

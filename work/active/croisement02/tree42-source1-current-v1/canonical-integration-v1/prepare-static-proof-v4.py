from pathlib import Path
import json,hashlib,shutil,copy
R=Path.cwd();I=Path(__file__).resolve().parent;B=I.parent;S=I/'packed-gpu-proof-v3';O=I/'static-gpu-proof-v4';O.mkdir(exist_ok=False)
def h(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(n,x):(O/n).write_text(json.dumps(x,indent=2)+'\n')
for n in ['run.mjs','admit.py','shared_admission.py','bounded-cdp.mjs','bounded-cdp.test.mjs','dev-dependencies.mjs','dev-dependencies.json','source-snapshot.json']:shutil.copyfile(S/n,O/n)
shutil.copyfile(I/'static-sampler-entry-v4.ts',O/'sampler-entry.ts')
p=O/'run.mjs';s=p.read_text().replace("gltf.animations?.length!==1||gltf.animations[0].name!==request.clip","(gltf.animations?.length??0)!==0").replace('c2-tree42-packed-v3','c2-tree42-static-v4').replace('frames:14','frames:2').replace('background:#454545','background:#163652');p.write_text(s)
r=json.loads((S/'requests.json').read_text())[0];routes=json.loads((S/'input-routes.json').read_text());routes.pop('model.glb',None);requests=[]
for name in ['model.glb','lossy.glb']:
 p=I/'publication-v3/library/3d-assets/croisement02/croisement02-tree-42'/name;x=copy.deepcopy(r);x['model']={'path':name,'sha256':h(p)};requests.append(x);routes[name]=str(p)
save('requests.json',requests);save('request.json',requests[0]);routes['requests.json']=str(O/'requests.json');save('input-routes.json',routes);pins={str(p):h(p)for p in O.iterdir()if p.is_file()};pins.update({v:h(v)for v in routes.values()});save('frozen-inputs.json',pins);save('packet-pins.json',{p.name:h(p)for p in O.iterdir()if p.is_file()});print(O)

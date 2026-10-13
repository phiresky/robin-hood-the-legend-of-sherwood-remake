from pathlib import Path
import json,hashlib,shutil
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';S=B/'coherent-owner-proof-v27';O=B/'canonical-integration-v1/editable-gpu-proof-v5';O.mkdir(exist_ok=False)
def h(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(n,x):(O/n).write_text(json.dumps(x,indent=2)+'\n')
for n in ['run.mjs','admit.py','shared_admission.py','bounded-cdp.mjs','bounded-cdp.test.mjs','dev-dependencies.mjs','dev-dependencies.json','source-snapshot.json','sampler-entry.ts']:shutil.copyfile(S/n,O/n)
p=O/'run.mjs';p.write_text(p.read_text().replace('c2-tree42-v27','c2-tree42-editable-v5'))
requests=json.loads((S/'requests.json').read_text());routes=json.loads((S/'input-routes.json').read_text());routes={k:v for k,v in routes.items()if not k.startswith('phase-')};model=B/'canonical-integration-v1/editable-export-v5/model.glb';routes['model.glb']=str(model)
for request in requests:request['model']={'path':'model.glb','sha256':h(model)}
save('requests.json',requests);save('request.json',requests[0]);routes['requests.json']=str(O/'requests.json');save('input-routes.json',routes)
pins={str(p):h(p) for p in O.iterdir()if p.is_file()};pins.update({v:h(v)for v in routes.values()});pins[str(B/'canonical-integration-v1/editable-export-v5/loader-verification.json')]=h(B/'canonical-integration-v1/editable-export-v5/loader-verification.json');save('frozen-inputs.json',pins);save('packet-pins.json',{p.name:h(p)for p in O.iterdir()if p.is_file()});print(O)

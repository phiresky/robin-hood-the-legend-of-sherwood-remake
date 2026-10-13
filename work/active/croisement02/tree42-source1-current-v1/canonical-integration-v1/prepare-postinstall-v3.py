from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent;h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();proposal=json.loads((I/'publication-v3/publication-transaction-v5.json').read_text());writes={r['destination']:r for r in proposal['writes']};guard=(I/'library-loaded-mesh-guard-v1.js').read_text()
for source,dest in [('postinstall-eight-mission-v1','postinstall-eight-mission-v3'),('postinstall-library-v1','postinstall-library-v3')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input',ignore=shutil.ignore_patterns('overrides.json'))
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs','startup-smoke.tsx','postinstall-scope.json']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 deps=json.loads((D/'root-input/dependencies.json').read_text())
 for key,row in deps.items():
  if key in writes:row['sha256']=writes[key]['sha256']
 (D/'root-input/dependencies.json').write_text(json.dumps(deps,indent=2)+'\n');scope=json.loads((D/'postinstall-scope.json').read_text());scope['proposal_sha256']=h(I/'publication-v3/publication-transaction-v5.json');(D/'postinstall-scope.json').write_text(json.dumps(scope,indent=2)+'\n')
 if 'library' in dest:
  p=D/'check.js';s=p.read_text();s=s.replace(' const doc=v.bindings.document()',guard+' const doc=v.bindings.document()',1);s=s.replace(" const gi=doc.groups", " await wait(()=>loadedGroupProof(group.id),'loaded original Tree42 meshes and textures');check('Original Tree42 actual loaded resources',true,loadedGroupProof(group.id));\n const gi=doc.groups",1);s=s.replace(' const save=['," await wait(()=>loadedGroupProof(inserted.id),'loaded inserted Tree42 meshes and textures');check('Inserted Tree42 actual loaded resources',true,loadedGroupProof(inserted.id));\n const save=[",1);p.write_text(s)
  p=D/'reload-check.js';s=p.read_text();s=s.replace(" const v=window.reviewViewport,", " const cfg=await(await fetch('/tree42-config.json')).json();\n const v=window.reviewViewport,",1);s=s.replace(" check('Full reload",guard+" const wait=async(fn,label)=>{for(let i=0;i<1800;i++){if(fn())return;window.samplerProgress={stage:label,iteration:i};await new Promise(r=>setTimeout(r,100))}throw Error('Timeout '+label)};\n await wait(()=>loadedGroupProof(e.inserted_id),'reloaded inserted Tree42 actual meshes and textures');check('Reloaded inserted actual loaded resources',!!loadedGroupProof(e.inserted_id));\n check('Full reload",1);s=s.replace("checks,expected:e", "checks,expected:e,loaded_meshes:loadedGroupProof(e.inserted_id)");p.write_text(s)
  p=D/'run.mjs';s=p.read_text();needle="for(const[path,sha256]of consumed)";assert needle in s
  check="const cfg=JSON.parse(await readFile(join(packet,'config.json')));const asset='3d-assets/croisement02/croisement02-tree-42/';const exact=(name,digest)=>{const r=deps[asset+name];return r&&r.sha256===digest&&consumed.get(r.path)===digest};if(!(exact('model.glb',cfg.static_model_sha256)||exact('lossy.glb',cfg.lossy_sha256))||consumed.get(deps['3d-assets/index.json'].path)!==deps['3d-assets/index.json'].sha256)throw Error('Actual reusable model/catalog descriptor resource closure missing');"
  s=s.replace(needle,check+needle,1);p.write_text(s)
 pins={str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')

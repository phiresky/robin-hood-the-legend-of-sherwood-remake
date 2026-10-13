from pathlib import Path
import json,hashlib,subprocess
R=Path.cwd();B=R/'work/active/croisement02/tree42-source1-current-v1';I=B/'coherent-owner-body-v27';P=B/'coherent-owner-proof-v27';old=B/'coherent-owner-proof-v26';assert not P.exists();P.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,d):p.write_text(json.dumps(d,indent=2)+'\n')
assert json.loads((I/'focused-raster-proof.json').read_text())['status']=='PASS_FOCUSED_CPU_SHARED_EDGE_COVERAGE';assert len(json.loads((I/'actual-gltfloader-cpu-proof.json').read_text())['rows'])==14
requests=json.loads((old/'requests.json').read_text());routes=json.loads((old/'input-routes.json').read_text())
for phase,req in enumerate(requests):
 model=I/f'phase-{phase:02}.glb';req['model']={'path':model.name,'sha256':sha(model)};routes[model.name]=str(model)
routes['requests.json']=str(P/'requests.json');save(P/'requests.json',requests);save(P/'request.json',requests[0]);save(P/'input-routes.json',routes)
for name in ['run.mjs','admit.py','shared_admission.py','dev-dependencies.mjs','dev-dependencies.json','bounded-cdp.mjs','bounded-cdp.test.mjs','sampler-entry.ts','source-snapshot.json']:(P/name).write_bytes((old/name).read_bytes())
p=P/'run.mjs';p.write_text(p.read_text().replace('c2-tree42-v26','c2-tree42-v27'))
q=B/'compare-coherent-v27.py';q.write_text((B/'compare-coherent-v26.py').read_text().replace('coherent-owner-proof-v26','coherent-owner-proof-v27').replace('coherent-owner-actual-comparison-v26','coherent-owner-actual-comparison-v27').replace('coherent-owner-body-v26','coherent-owner-body-v27').replace('saved-topology-and-representation-proof.json','construction.json'));subprocess.run(['python3',str(q),'--self-test'],check=True)
save(P/'review-status.json',{'status':'PRIVATE_DIAGNOSTIC_ROOT_LAUNCH_ONLY','cwd':str(R),'launch':'python3 '+str(P.relative_to(R)/'admit.py'),'comparisons':['python3 '+str(q.relative_to(R)),'python3 '+str((B/'compare-cell-v27.py').relative_to(R))],'changes':'Uniform factor5 interpolation of one12-triangle closed moving-owner cell;144 new vertices and288 new triangles. Original material/image/alpha/static/wood/role data unchanged.','geometry_review':'Root reviewed actual V26 corrected four-angle views at poses0/7; no gross defect. No user geometry/appearance approval.','scope':'V26 original broader comparison remains disclosed; V27 additionally requires exact entire actual outside-source preservation against V26.'})
pins={str(p):sha(p)for p in P.iterdir()if p.is_file()};pins.update({v:sha(Path(v))for v in routes.values()})
for p in [q,B/'compare-cell-v27.py',B/'compare-prototype-v3.py',B/'build-cell-refinement-v27.py',B/'audit-cell-refinement-v27.py',B/'loader-coherent-owner-body-v27.mjs',I/'construction.json',I/'focused-raster-proof.json',I/'actual-gltfloader-cpu-proof.json',B/'static-background-scope-v3/scope.json']:pins[str(p)]=sha(p)
pins.update(json.loads((B/'static-background-scope-v3/scope.json').read_text())['pins']);oldroot=old/'browser-v1';manifest=json.loads((oldroot/'manifest.json').read_text());pins[str(oldroot/'manifest.json')]=sha(oldroot/'manifest.json')
for phase,f in enumerate(manifest['rows'][0]['frames']):
 for key in ['color','depth']:pins[str(oldroot/f[key]['path'])]=f[key]['sha256']
 p=B/f'review-v1/native-{phase:02}.png';pins[str(p)]=sha(p)
save(P/'frozen-inputs.json',pins);save(P/'packet-pins.json',{p.name:sha(p)for p in P.iterdir()if p.is_file()and p.name!='packet-pins.json'});subprocess.run(['python3',str(P/'admit.py'),'--verify-only'],cwd=R,check=True)

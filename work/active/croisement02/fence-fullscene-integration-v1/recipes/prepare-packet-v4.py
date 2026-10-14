"""Immutable candidate catalog plus live protected-row gate; never installed proof."""
from pathlib import Path
import hashlib,json,shutil,importlib.util,subprocess
L=Path(__file__).resolve().parent.parent;S=L/'browser-packet-v3';D=L/'browser-packet-v4';I=L.parent/'tree42-source1-current-v1/canonical-integration-v1'
def h(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
comparison=json.loads((L/'root-input/catalog-current-v4/comparison.json').read_text());assert comparison['status']=='PASS_SCOPE_UNCHANGED'
snapshot=L/'root-input/catalog-current-v4/index.json';assert h(snapshot)==comparison['current_sha256']
D.mkdir(exist_ok=False)
for name in json.loads((S/'packet-pins.json').read_text()):
 p=D/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(S/name,p)
depfile=D/'root-input/dependencies.json';deps=json.loads(depfile.read_text());canonical=deps['3d-assets/index.json']['path'];assert deps['3d-assets/index.json']['sha256']==comparison['old_sha256'];deps['3d-assets/index.json']={'path':str(snapshot),'sha256':comparison['current_sha256']};depfile.write_text(json.dumps(deps,indent=2)+'\n')
shutil.copyfile(L/'root-input/catalog-current-v4/comparison.json',D/'root-input/catalog-comparison.json')
spec=importlib.util.spec_from_file_location('scope',I/'scoped-catalog-rebase-v1.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
catalog=json.loads(snapshot.read_bytes());protected=m.protected_ids(catalog,[json.loads((L/'root-input/current-scene.json').read_text())],deps);rows=m.rows(catalog)
policy={'canonical_path':canonical,'candidate_snapshot_sha256':h(snapshot),'headers_sha256':m.digest({k:v for k,v in catalog.items() if k!='assets'}),'protected_rows':{k:m.digest(rows[k]) for k in sorted(protected)},'protected_order':[r['id'] for r in catalog['assets'] if r['id'] in protected]}
(D/'catalog-scope-policy.json').write_text(json.dumps(policy,indent=2)+'\n');shutil.copyfile(L/'recipes/live-catalog-scope.py',D/'live-catalog-scope.py')
p=D/'admit.py';s=p.read_text();needle=" subprocess.run(['node','--expose-gc',str(O/'run.mjs'),'--verify-only'],cwd=R,check=True)";assert needle in s;s=s.replace(needle," subprocess.run(['python3',str(O/'live-catalog-scope.py'),str(O/'live-catalog-preflight.json')],cwd=R,check=True)\n"+needle);needle="  record('attempt-terminal',{'exit_code':result.returncode})";assert needle in s;s=s.replace(needle,needle+"\n  if result.returncode==0:subprocess.run(['python3',str(O/'live-catalog-scope.py'),str(O/'browser-v1/live-catalog-postflight.json')],cwd=R,check=True)");p.write_text(s)
p=D/'run.mjs';s=p.read_text().replace("status:'FENCE_FULLSCENE_AND_RELOAD_PASS_PENDING_ROOT_VISUAL_REVIEW',rounds","status:'FENCE_STAGED_CANDIDATE_FULLSCENE_AND_RELOAD_PASS_PENDING_ROOT_VISUAL_REVIEW',proof_scope:'Frozen full catalog candidate; live scoped rows checked separately. Installed runtime proof required after publication.',rounds");p.write_text(s)
p=D/'packet-scope.json';scope=json.loads(p.read_text());scope['status']='PREPARED_STAGED_CANDIDATE_FULLSCENE_FENCE';scope['catalog_delivery']={'mode':'immutable full catalog snapshot','sha256':h(snapshot),'protected_rows_checked_live':True,'installed_proof':False};scope['promotion_gate']='Run live-catalog-scope.py immediately before scoped publication under root publication lock; preserve unrelated current rows. Actual installed-runtime verification remains separate.';p.write_text(json.dumps(scope,indent=2)+'\n')
(D/'packet-pins.json').write_text(json.dumps({str(p.relative_to(D)):h(p) for p in D.rglob('*') if p.is_file()},indent=2)+'\n')
for n in ['check.js','run.mjs']:subprocess.run(['node','--check',str(D/n)],check=True)
print(D,flush=True)

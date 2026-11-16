"""New transaction/browser attempt after complete rollback; preserve payload and strict validators."""
from pathlib import Path
import json,hashlib,shutil,subprocess
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';V=B/'bank052-publication-oct25-v3';W=B/'bank052-publication-oct25-v4';P0=B/'bank-archer-mounds-browser-oct25-v2';P=B/'bank-archer-mounds-browser-oct25-v3';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text());dump=lambda p,v:Path(p).write_text(json.dumps(v,indent=2)+'\n')
j=V/'root-transaction/transaction/journal.json';journal=load(j);old=V/'root-transaction/plan.json';assert journal['phase']=='ROLLED_BACK' and journal['plan_sha256']==sha(old) and len(journal['files'])==141
W.mkdir(exist_ok=False);(W/'root-transaction').mkdir()
for name in ['execute_transaction.py','validate.mjs','private-validation.json','expected-install.json','bundle-manifest.json','retention-additions.json']:shutil.copy2(V/name,W/name)
shutil.copytree(V/'core',W/'core');plan=load(old);plan['attempt']={'revision':4,'reason':'Fresh attempt after strict runtime-stability validator rejected concurrent shared-code changes; approved payload and validators unchanged','previous_plan':str(old),'previous_plan_sha256':sha(old),'previous_journal':str(j),'previous_journal_sha256':sha(j),'previous_phase':journal['phase'],'rolled_back_records':141};plan['rows_only']['retention']['additions']=str(W/'retention-additions.json');dump(W/'root-transaction/plan.json',plan)
assert plan['records']==load(old)['records'];assert sha(W/'execute_transaction.py')==sha(V/'execute_transaction.py');assert sha(W/'validate.mjs')==sha(V/'validate.mjs')
for r in plan['records']:
 if r['source']!='SET_AT_SEAL':assert sha(r['source'])==r['new_sha256'],r['source']
pins=[W/'root-transaction/plan.json',W/'retention-additions.json',W/'execute_transaction.py',W/'validate.mjs',W/'private-validation.json',W/'expected-install.json',*list((W/'core').glob('*.py'))];dump(W/'root-transaction/executor-pins.json',{str(p):sha(p) for p in pins})
assert not(P0/'browser-result').exists(),'Prior browser packet launched; reconcile before cloning';assert load(P0/'manifest.json')['runtime_sealed'] is False
shutil.copytree(P0,P,ignore=shutil.ignore_patterns('__pycache__'));expected=load(P/'expected-own-rows.json');matches=[r for r in expected['plans'] if r['path']==str(old)];assert len(matches)==1;matches[0].update(path=str(W/'root-transaction/plan.json'),sha256=sha(W/'root-transaction/plan.json'));dump(P/'expected-own-rows.json',expected)
m=load(P/'manifest.json');m.update(plan=str(W/'root-transaction/plan.json'),plan_sha256=sha(W/'root-transaction/plan.json'),runtime_sealed=False,status='PREPARED_UNSEALED_NOT_LAUNCHED');m['supersedes']={'packet':str(P0),'manifest_sha256':sha(P0/'manifest.json'),'reason':'Bind fresh bank transaction after rolled-back prior attempt'}
m['pins']={str(f):sha(f) for f in P.rglob('*') if f.is_file() and f.name!='manifest.json' and '__pycache__' not in f.parts};m['pins'].update({str(f):sha(f) for f in Path(__file__).parent.glob('*.py')});dump(P/'manifest.json',m)
for f,h in m['pins'].items():assert sha(f)==h
subprocess.run(['node','--check',str(P/'run.mjs')],check=True)
dump(W/'retry-preparation.json',{'status':'FRESH_ATTEMPT_PREPARED_NO_CANONICAL_WRITES','records':141,'records_identical_to_prior':True,'executor_and_global_validator_identical':True,'previous_rolled_back_journal_sha256':sha(j),'plan_sha256':sha(W/'root-transaction/plan.json'),'browser_manifest_sha256':sha(P/'manifest.json'),'browser_packet':str(P),'no_browser_launched':True});print((W/'retry-preparation.json').read_text())

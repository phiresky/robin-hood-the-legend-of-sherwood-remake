"""Create a new release revision retaining the complete paid request, raw result and local restoration evidence."""
from pathlib import Path
import json,hashlib,shutil,collections
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'bank052-rear-correction-oct25-v3';V1=B/'bank052-publication-oct25-v1';W=B/'bank052-publication-oct25-v2';W.mkdir(exist_ok=False);out=W/'root-transaction';out.mkdir();sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();load=lambda p:json.loads(Path(p).read_text());dump=lambda p,v:Path(p).write_text(json.dumps(v,indent=2)+'\n')
for n in ['execute_transaction.py','validate.mjs','private-validation.json','expected-install.json']:shutil.copy2(V1/n,W/n)
shutil.copytree(V1/'core',W/'core');p=load(V1/'root-transaction/plan.json');p['supersedes']={'plan':str(V1/'root-transaction/plan.json'),'sha256':sha(V1/'root-transaction/plan.json'),'reason':'Add complete paid generation/request/input/restoration retention; no library payload or serialization guard changes'}
retain={}
for folder in ['experiment','input','restored','candidate-v2/views']:
 for f in (O/folder).rglob('*'):
  if f.is_file():retain['texture-generation/'+str(f.relative_to(O))]=f
for name in ['generation-driver.ts','generation-run.json','generation-started.json','root-input-decision-oct25.json','receiver-report.json','receiver-samples.npz','protected-game-camera-texels.png','receiver-semantic-padded.png','padding-audit.json','direct-hit-coverage.npz','supplement-direct-hit.npz','prior130-check.json','coverage-trace.json','residual-normal-probe.json','render-spec.json','supplement-spec.json']:
 retain['texture-generation/'+name]=O/name
for name in ['guard-trace.json','additional-native-guard.png','bake-report.json','render-report.json']:
 retain['texture-generation/native-guard/'+name]=O/'candidate-v2'/name
retain['recipes/retain_paid_release_v2.py']=Path(__file__).resolve();files=[]
for dest,src in retain.items():
 assert src.is_file(),src;p['records'].insert(0,{'source':str(src),'target':str(Path(p['final_bundle'])/dest),'old_sha256':None,'new_sha256':sha(src),'operation':'create','kind':'retention_bundle_file'});files.append({'path':Path(p['final_bundle']).name+'/'+dest,'sha256':sha(src),'bytes':src.stat().st_size,'role':'paid input, request, raw output, local restore or receiver proof'})
m=load(V1/'bundle-manifest.json');m['files']+=files;m['paid_generation_retention']={'complete_experiment_directory':True,'approved_input_directory':True,'local_restoration_directory':True,'native_guard_and_coverage':True,'mask_sent':False};dump(W/'bundle-manifest.json',m)
a=load(V1/'retention-additions.json');a['files']+=files
for f in a['files']:
 if f['path'].endswith('/retention.json'):f.update(sha256=sha(W/'bundle-manifest.json'),bytes=(W/'bundle-manifest.json').stat().st_size)
dump(W/'retention-additions.json',a)
for r in p['records']:
 if r['source']==str(V1/'bundle-manifest.json'):r.update(source=str(W/'bundle-manifest.json'),new_sha256=sha(W/'bundle-manifest.json'))
p['rows_only']['retention']['additions']=str(W/'retention-additions.json');p['counts']={'records':len(p['records']),'by_kind':dict(collections.Counter(r['kind'] for r in p['records']))};assert len({r['target'] for r in p['records']})==len(p['records']);dump(out/'plan.json',p)
pins=[out/'plan.json',W/'retention-additions.json',W/'execute_transaction.py',W/'validate.mjs',W/'private-validation.json',W/'expected-install.json',*list((W/'core').glob('*.py'))];dump(out/'executor-pins.json',{str(f):sha(f) for f in pins})
for r in p['records']:
 if r['source']!='SET_AT_SEAL':assert sha(r['source'])==r['new_sha256']
print(json.dumps({'plan_sha256':sha(out/'plan.json'),'records':len(p['records']),'added_paid_files':len(files),'added_bytes':sum(f['bytes'] for f in files)}))

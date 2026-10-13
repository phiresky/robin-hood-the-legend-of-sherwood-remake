"""Root-owned shared admission for only the existing final Tree42 state dispatch."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,signal,subprocess,time,shutil
I=Path(__file__).resolve().parent;p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--verify-only',action='store_true');args=p.parse_args();O=args.output.resolve();plan=json.loads((I/'final-entrypoint-installer-v1/plan.json').read_text());F=Path(plan['final_root']);MOTION='c3e6cb47c222bd19908a8a505fb9d6cad6de32a14d8f1ba54cc6dcf013358602'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify():
 for row in plan['records']:assert sha(Path(row['target']))==row['new_sha256'],'Installed entrypoint drift'
 for row in plan['protected']:assert sha(Path(row['path']))==row['sha256'],'Protected dispatch/model drift'
 rows=json.loads((I/'retention-addition-v1/install-plan.json').read_text())['writes']
 for row in rows:
  if row['destination'].startswith('tree42-v27/'):assert sha(F/row['destination'])==row['sha256'],'Final recipe input drift'
 raw=subprocess.check_output(['python3',str(F/'reproduce_states.py'),'--output',str(O/'dispatch'),'--list'],cwd=F);commands=json.loads(raw);selected=[r[1]for r in commands if r[0]=='tree42'];assert len(selected)==1
 command=selected[0];assert command==['/usr/bin/blender','--background','--factory-startup','--threads','2','--python-exit-code','1','--python',str(F/'export_tree42_motion.py'),'--',str(O/'dispatch/tree42')],'Unexpected existing Tree42 dispatch command'
 return command,raw
command,listing=verify();print(json.dumps({'status':'FINAL_EXISTING_TREE42_DISPATCH_VERIFIED_NO_LAUNCH','command':command}),flush=True)
if args.verify_only:raise SystemExit(0)
assert not O.exists(),'Preserve old outputs';O.mkdir(parents=True)
spec=importlib.util.spec_from_file_location('shared_admission',I/'postinstall-eight-mission-v3/shared_admission.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);events=[];child=None
def record(event,detail):
 events.append({'event':event,'time':time.time(),'detail':detail});(O/'admission.json').write_text(json.dumps(events,indent=2)+'\n');print(json.dumps(events[-1]),flush=True)
def ready():
 ok,detail=m.resources_ready();detail['free_bytes']=shutil.disk_usage(O).free;return ok and detail['free_bytes']>=10*1024**3,detail
def stop(signum,frame):
 record('signal',{'signal':signum})
 if child is not None and child.poll() is None:
  os.killpg(child.pid,signum)
  try:child.wait(timeout=10)
  except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
 raise SystemExit(128+signum)
signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop)
handles=m.acquire_exclusive(m.POOL,1,ready,record)
try:
 actual,new_listing=verify();assert actual==command and new_listing==listing,'Dispatch changed while queued';(O/'dispatch-list.json').write_bytes(listing);(O/'dispatch').mkdir()
 with (O/'tree42.log').open('x') as log:
  child=subprocess.Popen(command,cwd=F,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,pass_fds=tuple(h.fileno()for h in handles));record('child-started',{'pid':child.pid,'command':command});code=child.wait();record('attempt-terminal',{'exit_code':code});assert code==0,'Tree42 existing dispatch failed'
 model=O/'dispatch/tree42/export/model.glb';receipt=O/'dispatch/tree42/portable-export.json';r=json.loads(receipt.read_text());assert sha(model)==MOTION and r['status']=='PASS_PORTABLE_CURRENT_TREE42_MOTION_EXPORT_EXACT' and r['models']==[{'kind':'tree42','sha256':MOTION}]
 verify();(O/'result.json').write_text(json.dumps({'status':'PASS_EXISTING_FINAL_TREE42_DISPATCH_EXACT','final_root':str(F),'unchanged_dispatch_sha256':sha(F/'reproduce_states.py'),'entrypoint_sha256':sha(F/'export_tree42_motion.py'),'model_sha256':sha(model),'portable_receipt_sha256':sha(receipt),'command':command,'other_dispatches_executed':False},indent=2)+'\n')
except BaseException as e:
 record('failure',{'error':str(e)});raise
finally:
 for handle in handles:handle.close()
 record('released',{})
record('terminal',{'exit_code':0})

"""Root launches only: qualify installed final Tree42 recipes under shared admission."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,os,signal,subprocess,time,shutil
I=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);p.add_argument('--verify-only',action='store_true');args=p.parse_args();O=args.output.resolve()
plan=json.loads((I/'retention-addition-v1/install-plan.json').read_text());F=Path(plan['target_root']);B=F/'tree42-v27'
rows=[r for r in plan['writes'] if r['destination'].startswith('tree42-v27/')]
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def verify():
 for r in rows:assert digest(F/r['destination'])==r['sha256'],'Final file drift '+r['destination']
 return len(rows)
print(json.dumps({'final_location_pins':verify(),'heavy_job_launched':False}),flush=True)
if args.verify_only:raise SystemExit(0)
assert not O.exists(),'Preserve old outputs'
O.mkdir(parents=True)
spec=importlib.util.spec_from_file_location('shared_admission',I/'postinstall-eight-mission-v3/shared_admission.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
events=[];child=None

def record(event,detail):
 events.append({'event':event,'time':time.time(),'detail':detail});(O/'admission.json').write_text(json.dumps(events,indent=2)+'\n');print(json.dumps(events[-1]),flush=True)
def ready():
 ok,detail=m.resources_ready();detail['free_bytes']=shutil.disk_usage(O).free
 return ok and detail['free_bytes']>=10*1024**3,detail
def stop(signum,frame):
 if child is not None and child.poll() is None:
  os.killpg(child.pid,signum)
  try:child.wait(timeout=10)
  except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
 raise SystemExit(128+signum)
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
commands=[('motion',['python3',str(B/'recipes/reproduce_motion.py'),'--output',str(O/'motion')]),('static',['python3',str(B/'recipes/reproduce_static.py'),'--output',str(O/'static/model.glb')]),('editable',['/usr/bin/blender','--background',str(B/'canonical-integration-v1/editable-v3/model.blend'),'--threads','2','--python-exit-code','1','--python',str(B/'recipes/verify_editable.py'),'--','--output',str(O/'editable.json')])]
try:
 for name,command in commands:
  handles=m.acquire_exclusive(m.POOL,1,ready,record)
  try:
   verify()
   with (O/(name+'.log')).open('x') as log:
    child=subprocess.Popen(command,cwd=F,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,pass_fds=tuple(h.fileno()for h in handles));record('child-started',{'phase':name,'pid':child.pid,'command':command});code=child.wait();record('attempt-terminal',{'phase':name,'exit_code':code});assert code==0,(name,code)
  finally:
   for handle in handles:handle.close()
   record('released',{'phase':name})
 assert digest(O/'motion/model.glb')=='c3e6cb47c222bd19908a8a505fb9d6cad6de32a14d8f1ba54cc6dcf013358602'
 assert digest(O/'static/model.glb')=='1aaf98d1666c77d6ae8578c710b28631e527319e49972720b22f1a37c653cd4a'
 assert json.loads((O/'editable.json').read_text())['status']=='PASS_FINAL_LOCATION_PACKED_EDITABLE_ALL14_PHASES'
 verify();(O/'result.json').write_text(json.dumps({'status':'PASS_FINAL_LOCATION_MOTION_STATIC_EXACT_AND_PACKED_EDITABLE','final_root':str(F),'verified_inputs':len(rows),'motion_sha256':digest(O/'motion/model.glb'),'static_sha256':digest(O/'static/model.glb'),'editable_receipt_sha256':digest(O/'editable.json'),'scope':'Tree42 only; dispatch and retention manifest update still root-owned'},indent=2)+'\n');record('terminal',{'exit_code':0})
except BaseException as e:
 record('terminal',{'error':str(e),'exit_code':1});raise

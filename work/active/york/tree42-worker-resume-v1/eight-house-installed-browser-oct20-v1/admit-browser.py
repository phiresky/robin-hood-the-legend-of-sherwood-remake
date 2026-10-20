"""Root releases this single heavy job; includes full scene load in shared admission."""
from pathlib import Path
import hashlib,importlib.util,json,os,resource,shutil,signal,subprocess,time,argparse
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';P=L/'eight-house-installed-browser-oct20-v1';O=P/'root-browser-run-v1';parser=argparse.ArgumentParser();parser.add_argument('--verify-only',action='store_true');parser.add_argument('--port',type=int,default=5195);a=parser.parse_args();authority=json.loads((P/'authority.json').read_text())
def verify():
 for path,expected in authority['files'].items():
  with Path(path).open('rb')as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==expected,path
verify()
if a.verify_only:print('ALL_SOURCE_RUNTIME_AND_SCENE_INPUTS_VERIFIED_NO_BROWSER');raise SystemExit(0)
assert not O.exists();O.mkdir();helper=R/'work/active/croisement02/tree42-source1-current-v1/canonical-integration-v1/postinstall-eight-mission-v3/shared_admission.py';s=importlib.util.spec_from_file_location('shared',helper);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);assert str(m.POOL)=='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots';events=[];child=None

def record(event,detail):
 events.append({'event':event,'time':time.time(),'detail':detail});(O/'admission.json').write_text(json.dumps(events,indent=2)+'\n');print(json.dumps(events[-1]),flush=True)
def ready():
 ok,d=m.resources_ready();d['free_bytes']=shutil.disk_usage(R).free;return ok and d['free_bytes']>=10*1024**3,d
def stop(sig,frame):
 record('signal',{'signal':sig})
 if child is not None and child.poll() is None:
  os.killpg(child.pid,sig)
  try:child.wait(timeout=10)
  except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait()
 raise SystemExit(128+sig)
signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop);handles=m.acquire_exclusive(m.POOL,4,ready,record)
try:
 verify();command=['bash',str(P/'serve-browser.sh'),str(a.port)]
 with (O/'browser.log').open('x') as log:
  child=subprocess.Popen(command,cwd=R,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'YORK_SAVED_READBACK_ADMITTED':'1'},start_new_session=True,pass_fds=tuple(f.fileno() for f in handles));record('child-started',{'pid':child.pid,'command':command});code=child.wait();record('attempt-terminal',{'exit_code':code,'maxrss_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss})
 verify()
finally:
 for f in handles:f.close()
 record('released',{})
record('terminal',{'exit_code':code});raise SystemExit(code)

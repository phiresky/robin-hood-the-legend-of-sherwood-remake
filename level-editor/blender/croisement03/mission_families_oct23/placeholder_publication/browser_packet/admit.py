"""Root-only launch (post-install only): all four shared FIFO slots plus the shared browser flock."""
import importlib.util,json,hashlib,subprocess,sys,fcntl,time,shutil,os,signal,socket,urllib.request
from pathlib import Path
BASE=Path(__file__).resolve().parent;cfg=json.loads((BASE/'manifest.json').read_text());ROOT=Path(cfg['root']);sp=importlib.util.spec_from_file_location('shared_browser_admission',BASE/'protocol.py');mod=importlib.util.module_from_spec(sp);sp.loader.exec_module(mod)
def verify():
 assert cfg.get('runtime_sealed') is True, 'Root must seal the current runtime with seal-runtime.py after installation'
 plan=Path(cfg['plan']);assert hashlib.sha256(plan.read_bytes()).hexdigest()==cfg['plan_sha256'],'Publication plan changed'
 for row in json.loads(plan.read_text())['records']:
  t=Path(row['target'])
  if row['kind']=='final_retention_index':  # shared additive index: later bundles may append; require our records to persist
   staged=json.loads(Path(row['source']).read_text());live=json.loads(t.read_text());have={(f['path'],f['sha256']) for f in live['files']}
   assert live.get('archer01_placeholder_state_oct23_update')==staged['archer01_placeholder_state_oct23_update'] and all((f['path'],f['sha256']) in have for f in staged['files']),'Placeholder retention records missing from '+str(t)
   continue
  assert t.is_file() and hashlib.sha256(t.read_bytes()).hexdigest()==row['new_sha256'],'Placeholder publication must be installed first: '+row['target']
 if cfg.get('source_membership'):
  members = sorted(str(p) for d in cfg['source_directories'] for p in (ROOT/d).rglob('*') if p.is_file() and '.test.' not in p.name)
  assert members == cfg['source_membership'], 'Runtime source membership changed'
 for p,h in cfg['pins'].items():
  with Path(p).open('rb')as f:assert hashlib.file_digest(f,'sha256').hexdigest()==h,p
verify()
if '--verify-only'in sys.argv:print('PASS_FROZEN_C3_ARCHER01_PLACEHOLDER_PACKET_NO_BROWSER');raise SystemExit
assert '--root-approved-run'in sys.argv,'Root admission only; verify with --verify-only'
out=BASE/'browser-result';out.mkdir(exist_ok=False);procs=[];logs=[]
def record(event,detail):
 with(out/'events.jsonl').open('a')as f:f.write(json.dumps(dict(event=event,time=time.time(),**detail))+'\n')
 print(event,detail,flush=True)
def ready():
 allowed,info=mod.resources_ready();disk=shutil.disk_usage(BASE).free;profile=shutil.disk_usage(cfg['profile_parent']).free;return allowed and min(disk,profile)>=10*1024**3,{**info,'free_bytes':disk,'profile_free_bytes':profile}
def stop(signum,_frame):
 for child in reversed(procs):
  if child.poll()is None:os.killpg(child.pid,signum)
 raise SystemExit(128+signum)
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop);handles=mod.acquire_exclusive(Path(cfg['pool']),4,ready,record)
try:
 verify();assert ready()[0];s=socket.socket();s.bind(('127.0.0.1',cfg['port']));s.close();env=os.environ.copy();env['EDITOR_LIBRARY']=cfg['library'];log=(out/'vite.log').open('w');logs.append(log);server=subprocess.Popen(['node',str(ROOT/'level-editor/app/node_modules/vite/bin/vite.js'),'--config',str(BASE/'vite.nowatch.config.mjs'),'--host','127.0.0.1','--port',str(cfg['port']),'--strictPort'],cwd=ROOT/'level-editor/app',env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);procs.append(server);url=f'http://127.0.0.1:{cfg["port"]}'
 for i in range(120):
  assert server.poll()is None,'Vite exited'
  try:
   with urllib.request.urlopen(url+'/@fs/'+str(BASE/'index.html'),timeout=1)as r:assert r.status==200
   break
  except OSError:time.sleep(.5)
 else:raise RuntimeError('Vite startup timeout')
 env.update(CHROME='chromium',TEST_PACKET=str(BASE),PROFILE_PARENT=cfg['profile_parent'],TEST_TIMEOUT='7000000',TEST_EVALUATE_TIMEOUT='30000',TEST_ARTIFACT_DIR=str(out/'artifacts'),TEST_PROGRESS='1');log=(out/'browser.log').open('w');logs.append(log);browser=subprocess.Popen(['node',str(BASE/'run.mjs'),url],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,pass_fds=tuple(h.fileno()for h in handles));procs.append(browser);code=browser.wait(timeout=7200);verify();record('terminal',{'returncode':code});raise SystemExit(code)
finally:
 for child in reversed(procs):
  if child.poll()is None:
   os.killpg(child.pid,signal.SIGTERM)
   try:child.wait(timeout=10)
   except subprocess.TimeoutExpired:os.killpg(child.pid,signal.SIGKILL);child.wait(timeout=10)
 for log in logs:log.close()
 for h in handles:fcntl.flock(h,fcntl.LOCK_UN);h.close()
 record('released',{})

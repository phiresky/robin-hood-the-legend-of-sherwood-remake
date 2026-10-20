"""Root-only frozen cart box browser admission; four FIFO slots plus browser lock."""
import fcntl,hashlib,json,os,shutil,signal,subprocess,sys,time,urllib.request
from pathlib import Path
from run_full_map_admitted import acquire_exclusive,resources_ready
ROOT=Path.cwd();WT=Path(__file__).resolve().parents[3]
BASE=WT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/box-texture-bake-v6/actual-loader-v3'
POOL=ROOT/'level-editor/work/needs-review/lincoln-refinement/render-slots'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def verify():
 for p,h in json.loads((BASE/'pins.json').read_text()).items():
  assert sha(Path(p))==h,p

def http_preflight():
 cfg=json.loads((BASE/'config.json').read_text());rows=[]
 static=[BASE/'config.json',BASE/'index.html',Path(cfg['candidate']),Path(cfg['baseline']),Path(cfg['domain'])]
 for path in static:
  url='http://localhost:5180/@fs/'+str(path)
  with urllib.request.urlopen(url,timeout=20)as r:
   b=r.read();assert r.status==200 and (path.suffix=='.html' or hashlib.sha256(b).hexdigest()==sha(path)),url
   if path.suffix=='.html':assert b'cart_box_gpu_fixture_v3.mjs'in b and b'<script'in b,url
   assert 'text/html'not in r.headers.get('Content-Type','')or path.suffix=='.html',url
   rows.append({'url':url,'sha256':sha(path),'bytes':len(b)})
 for url in ['http://localhost:5180/@fs/'+str(WT/'level-editor/blender/croisement02/cart_box_gpu_fixture_v3.mjs'),'http://localhost:5180/src/gltf-loader.ts','http://localhost:5180/src/texture-display.ts','http://localhost:5180/node_modules/three/build/three.module.js']:
  with urllib.request.urlopen(url,timeout=20)as r:
   b=r.read();assert r.status==200 and ('javascript'in r.headers.get('Content-Type','')or 'ecmascript'in r.headers.get('Content-Type','')),url
   assert b'<html'not in b[:200].lower(),url;rows.append({'url':url,'served_sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)})
 (BASE/'http-preflight.json').write_text(json.dumps({'status':'PASS_EXISTING_VITE_ALLOWLIST_AND_MODULES_NO_BROWSER','requests':rows},indent=2)+'\n')
 return rows
verify()
if '--verify-only'in sys.argv:print('PASS_FROZEN_PACKET_NO_BROWSER');raise SystemExit
http_preflight()
if '--preflight-only'in sys.argv:print('PASS_HTTP_NO_BROWSER');raise SystemExit
assert ROOT!=WT,'Root launcher only'
root_sources={str(ROOT/p):sha(ROOT/p)for p in ['level-editor/app/src/gltf-loader.ts','level-editor/app/src/texture-display.ts','level-editor/app/tests/cdp.mjs']}
out=BASE/'admission-v1';out.mkdir(exist_ok=False)
(out/'root-source-pins.json').write_text(json.dumps(root_sources,indent=2)+'\n')
def record(event,detail):
 row={'event':event,'time':time.time(),'pid':os.getpid(),**detail}
 with(out/'events.jsonl').open('a')as f:f.write(json.dumps(row)+'\n')
 print(json.dumps(row),flush=True)
def ready():
 okay,d=resources_ready();free=shutil.disk_usage(BASE).free;d['free_bytes']=free
 return okay and free>=10*2**30,d
child=None
def interrupted(sig,_):
 if child is not None and child.poll()is None:os.killpg(child.pid,sig);child.wait()
 raise SystemExit(128+sig)
signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
handles=acquire_exclusive(POOL,4,ready,record)
try:
 verify();http_preflight()
 for p,h in root_sources.items():assert sha(Path(p))==h,p
 child=subprocess.Popen(['node',str(WT/'level-editor/blender/croisement02/cart_box_gpu_check_v3.mjs'),'--admitted'],cwd=ROOT,start_new_session=True,pass_fds=tuple(h.fileno()for h in handles));code=child.wait();verify()
 for p,h in root_sources.items():assert sha(Path(p))==h,p
 (out/'terminal.json').write_text(json.dumps({'exit_code':code})+'\n');raise SystemExit(code)
finally:
 for h in handles:fcntl.flock(h,fcntl.LOCK_UN);h.close()
 record('released',{})

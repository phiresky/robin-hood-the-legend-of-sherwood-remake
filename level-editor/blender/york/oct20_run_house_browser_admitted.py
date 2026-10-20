"""Root-only FIFO admission for the frozen three-house editor browser packet."""
from pathlib import Path
import argparse,hashlib,json,os,signal,subprocess,sys,shutil,time
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1/production-browser-v3';POOL=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots');RESERVE=10*1024**3
sys.path.insert(0,str(R/'level-editor/blender/croisement02'))
from run_full_map_admitted import acquire_exclusive
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def verify():
 pins=json.loads((B/'execution-pins.json').read_text());assert pins['browser_slot_count']==4 and pins['reserve_bytes']==RESERVE and pins['pool']==str(POOL)
 for row in pins['files']:assert sha(row['path'])==row['sha256'],row['path']
 config=json.loads((B/'config.json').read_text())
 for row in config['files']:
  assert row['url'].startswith('/@fs/');p=Path(row['url'][5:]);assert sha(p)==row['sha256'],str(p)
 for p,digest in config['protected_live_files'].items():assert sha(p)==digest,p
 assert len(config['scope_asset_ids'])==3
 return config

def main():
 p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');p.add_argument('--url',default='http://127.0.0.1:5180');a=p.parse_args();config=verify();cache=Path(config['browser_profile_root']);cache.mkdir(parents=True,exist_ok=True);assert len(str(cache))<45
 def record(event,detail):
  row={'event':event,'time_ns':time.time_ns(),'pid':os.getpid(),**detail}
  with (B/'admission.jsonl').open('a')as f:f.write(json.dumps(row)+'\n')
  print(json.dumps(row),flush=True)
 def ready():
  mem=int(next(x.split()[1]for x in Path('/proc/meminfo').read_text().splitlines()if x.startswith('MemAvailable:')))*1024
  output_free=shutil.disk_usage(B).free;cache_free=shutil.disk_usage(cache).free
  d={'mem_available_bytes':mem,'output_free_bytes':output_free,'cache_free_bytes':cache_free,'reserve_bytes':RESERVE}
  return min(mem,output_free,cache_free)>=RESERVE,d
 ok,detail=ready();record('preflight',{'resource_ready':ok,**detail,'pool':str(POOL),'slots':4,'browser_lock':str(POOL/'browser.lock'),'config_sha256':sha(B/'config.json'),'wrapper_sha256':sha(Path(__file__))})
 if not a.run:return 0 if ok else 2
 assert not (B/'result.json').exists(),'Refusing reused browser output'
 child=None
 def stop(sig,frame):
  if child is not None and child.poll()is None:os.killpg(child.pid,sig);child.wait()
  raise SystemExit(128+sig)
 signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop)
 handles=acquire_exclusive(POOL,4,ready,record)
 try:
  verify();ok,detail=ready();assert ok,detail
  record('all_locks_held',{'lock_paths':[str(POOL/f'{i}.lock')for i in range(4)]+[str(POOL/'browser.lock')],**detail})
  env=dict(os.environ,TMPDIR=str(cache));child=subprocess.Popen(['node',str(R/'level-editor/refinement/browser/verify_publication.mjs'),str(B/'config.json'),a.url],cwd=R,env=env,start_new_session=True,pass_fds=tuple(h.fileno()for h in handles));record('child_started',{'pid':child.pid});code=child.wait();record('child_terminal',{'returncode':code});return code if code>=0 else 128-code
 finally:
  for h in handles:h.close()
  record('released',{})
if __name__=='__main__':sys.exit(main())

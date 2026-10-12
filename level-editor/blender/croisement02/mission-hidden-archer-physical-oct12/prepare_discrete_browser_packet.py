"""Pin a root-only production loader proof; preparation never launches a browser."""
from pathlib import Path
import json, hashlib, shutil
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02'
OUT=BASE/'archer03-04-discrete-delivery-v3'
INPUT=BASE/'mission-hidden-archer-physical-oct12-v1/approved03-04-textures-v1/private-phase-integration-v1/browser-packet-v2'
SCRIPT=Path(__file__).parent

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def main():
 packet=OUT/'browser-packet-v3';packet.mkdir()
 pins={}
 def add(p):pins[str(p)]=sha(p)
 config=json.loads((OUT/'reader-config.json').read_text())
 for row in config['bindings']:
  for p in [row['contract'],row['source_contract'],row['mission_source']['data'],row['mission_source']['level']]:add(Path(p['path']))
 for p in [*config['models'].values(),*config['native_resources'].values()]:add(Path(p['path']))
 for folder in [ROOT/'level-editor/app/src',ROOT/'level-editor/shared/src']:
  for p in folder.rglob('*'):
   if p.is_file() and p.suffix in ['.ts','.tsx','.js','.json','.css']:add(p)
 for p in [SCRIPT/'discrete_phase_browser.ts',SCRIPT/'run_discrete_phase_browser.mjs',ROOT/'level-editor/app/tests/cdp.mjs',ROOT/'level-editor/pnpm-lock.yaml',OUT/'reader-config.json',OUT/'cpu-verification.json',INPUT/'plan.json']:add(p)
 shutil.copyfile(INPUT/'exclusive_pool.py',packet/'exclusive_pool.py');add(packet/'exclusive_pool.py')
 guard='''import argparse,json,hashlib,subprocess,os
from pathlib import Path
from exclusive_pool import acquire_exclusive
p=argparse.ArgumentParser();p.add_argument('--run',action='store_true');p.add_argument('--pool',type=Path);a=p.parse_args()
base=Path(__file__).resolve().parent;request=json.loads((base/'browser-request.json').read_text())
for name,h in request['pins'].items():assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==h,name
print('PREFLIGHT_PASS',len(request['pins']),flush=True)
if a.run:
 assert a.pool is not None and a.pool.is_dir(),'Existing authoritative pool required'
 def ready():
  available=int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024
  return available>=6*1024**3,{'available_bytes':available}
 def record(stage,detail):print(stage,json.dumps(detail),flush=True)
 handles=acquire_exclusive(a.pool,4,ready,record)
 try:
  env=dict(os.environ,ARCHER_DISCRETE_BROWSER_ADMITTED='1')
  subprocess.run(['node',request['runner'],str(base)],cwd=request['root'],env=env,check=True)
 finally:
  for h in handles:h.close()
'''
 with (packet/'admit.py').open('x')as f:f.write(guard)
 add(packet/'admit.py')
 request={'status':'ROOT_ONLY_PREPARED_NOT_EXECUTED','root':str(ROOT),'module':str(SCRIPT/'discrete_phase_browser.ts'),'runner':str(SCRIPT/'run_discrete_phase_browser.mjs'), 'config':pin(OUT/'reader-config.json'),'plan':pin(INPUT/'plan.json'),'pins':pins,'expected_occurrences':10,'expected_captures':50,'scope':'Production loader discrete playback, reset and mission retirement; existing appearance approval separate; no full scene/gameplay claims.'}
 with (packet/'browser-request.json').open('x')as f:json.dump(request,f,indent=2);f.write('\n')
 print(json.dumps({'packet':str(packet),'pins':len(pins),'browser_started':False}))
if __name__=='__main__':main()

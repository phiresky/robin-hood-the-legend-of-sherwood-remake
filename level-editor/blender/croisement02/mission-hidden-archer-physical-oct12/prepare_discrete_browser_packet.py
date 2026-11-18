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
 packet=OUT/'browser-packet-v5';packet.mkdir()
 pins={}
 def add(p):pins[str(p)]=sha(p)
 config=json.loads((OUT/'reader-config.json').read_text())
 for row in config['bindings']:
  for p in [row['contract'],row['source_contract'],row['mission_source']['data'],row['mission_source']['level']]:add(Path(p['path']))
 for p in [*config['models'].values(),*config['native_resources'].values()]:add(Path(p['path']))
 for folder in [ROOT/'level-editor/app/src',ROOT/'level-editor/shared/src']:
  for p in folder.rglob('*'):
   if p.is_file() and p.suffix in ['.ts','.tsx','.js','.json','.css']:add(p)
 for p in [SCRIPT/'discrete_phase_browser.ts',SCRIPT/'run_discrete_phase_browser.mjs',SCRIPT/'discrete_vite_config.mjs',SCRIPT/'check_discrete_module_closure.mjs',OUT/'closure-v1/module-closure.json',ROOT/'level-editor/app/tests/cdp.mjs',ROOT/'level-editor/pnpm-lock.yaml',OUT/'reader-config.json',OUT/'cpu-verification.json',INPUT/'plan.json']:add(p)
 shutil.copyfile(INPUT/'exclusive_pool.py',packet/'exclusive_pool.py');add(packet/'exclusive_pool.py')
 shutil.copyfile(SCRIPT/'admit_discrete_browser.py',packet/'admit.py')
 add(packet/'admit.py')
 request={'status':'ROOT_ONLY_PREPARED_NOT_EXECUTED','root':str(ROOT),'module':str(SCRIPT/'discrete_phase_browser.ts'),'runner':str(SCRIPT/'run_discrete_phase_browser.mjs'), 'config':pin(OUT/'reader-config.json'),'plan':pin(INPUT/'plan.json'),'pins':pins,'authoritative_pool':'/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots','resource_guards':{'minimum_available_ram_bytes':6*1024**3,'minimum_free_disk_bytes':2*1024**3},'expected_occurrences':10,'expected_captures':50,'scope':'Production loader discrete playback, reset and mission retirement; existing appearance approval separate; no full scene/gameplay claims.'}
 with (packet/'browser-request.json').open('x')as f:json.dump(request,f,indent=2);f.write('\n')
 print(json.dumps({'packet':str(packet),'pins':len(pins),'browser_started':False}))
if __name__=='__main__':main()

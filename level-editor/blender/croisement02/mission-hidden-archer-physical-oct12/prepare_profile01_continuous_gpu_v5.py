"""Freeze corrected material RGBA and animated-context evidence for root launch."""
from pathlib import Path
import json,hashlib,shutil
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];S=Path(__file__).parent;B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'continuous-volumes-v5';OUT=BASE/'root-gpu-v1';OUT.mkdir(exist_ok=False);pins={}
def pin(p):
 p=p.resolve();h=hashlib.sha256(p.read_bytes()).hexdigest();pins[str(p)]=h;return dict(path=str(p),sha256=h)
inputs=json.loads((BASE/'inputs.json').read_text());poses=[]
for r in inputs['rows']:
 p=BASE/r['phase']/'material-diagnostic-v5';im=Image.open(p/'known-source.png');target=OUT/(r['phase']+'-expected.png');im.crop((1,1,im.width-1,im.height-1)).save(target)
 poses.append(dict(phase=r['phase'],model=pin(p/'model-explicit-alpha.glb'),expected=pin(target),window=dict(x=int(r['frame']['top_left'][0]),y=int(r['frame']['top_left'][1]),width=r['frame']['size'][0],height=r['frame']['size'][1])))
old=B/'contact-candidate-v5/extraction-browser-v1';oldconfig=json.loads((old/'config.json').read_text());config=dict(poses=poses,contextFrames=[dict(frame=r['frame'],clip_time=r['clip_time'])for r in oldconfig['frames']],original=pin(Path(oldconfig['original']['path'])),limits=['Fourteen contexts are diagnostic; native source-owner partition pending.']);p=OUT/'config.json';p.write_text(json.dumps(config,indent=2)+'\n');configpin=pin(p)
for name in ['admit.py','exclusive_pool.py']:shutil.copyfile(old/name,OUT/name);pin(OUT/name)
for base in [ROOT/'level-editor/app/src',ROOT/'level-editor/shared/src']:
 for p in base.rglob('*'):
  if p.is_file():pin(p)
for name in ['continuous_profile01_gpu_v5.ts','run_extraction_context_browser_v6.mjs','extraction_vite_config.mjs','prepare_profile01_continuous_gpu_v5.py']:pin(S/name)
pin(ROOT/'level-editor/app/tests/cdp.mjs');pin(BASE/'explicit-alpha-glb-repair-v1.json');pin(BASE/'coverage-cosine-diagnostic-v1.json')
r=dict(status='ROOT_ONLY_PREPARED_NOT_EXECUTED',root=str(ROOT),module=str(S/'continuous_profile01_gpu_v5.ts'),runner=str(S/'run_extraction_context_browser_v6.mjs'),config=configpin,pins=pins,authoritative_pool='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots',resource_guards=dict(minimum_available_ram_bytes=6*1024**3,minimum_free_disk_bytes=10*1024**3),expected_occurrences=18,expected_captures=32,scope='Four actual corrected-GLB mission-pose native RGBA comparisons, plus fourteen before/after animated Tree00 contexts. Context source ownership and native draw order remain HOLD.')
(OUT/'browser-request.json').write_text(json.dumps(r,indent=2)+'\n');print(OUT)

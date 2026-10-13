"""Prepare immutable root-only extraction capture; never starts a browser."""
from pathlib import Path
import json,hashlib,shutil
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02';C=B/'connected-sprig-candidate-v12';P=C/'extraction-browser-v6';P.mkdir(exist_ok=True);S=Path(__file__).parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
pins={}
def pin(p):
 p=p.resolve();h=sha(p);pins[str(p)]=h;return dict(path=str(p),sha256=h)
owner=dict(kind='map-animation',index=5,sha256='bb7d7dcd841f0ca5ec52b627d52d2d1185df2eca8988f9e18dd159576ec0708d')
report=json.loads((C/'combined-source-context-v1/report.json').read_text());original=B/'temporal-v3-diagnostic-input/original/browser-v1';manifest=json.loads((original/'manifest.json').read_text());pin(original/'manifest.json');native=B/'temporal-v3-diagnostic-input/input/independent-native-windows'
rows=[]
original_phase_path=B/'connected-sprig-candidate-v11/combined-source-context-v1/report.json';pin(original_phase_path);original_phase_rows=json.loads(original_phase_path.read_text())['frames']
for row in report['frames']:
 i=row['frame'];model=pin(Path(row['model']['path']));assert model['sha256']==row['model']['sha256'];components=json.loads(Path(row['components']['path']).read_text());pin(Path(row['components']['path']));components['owner']=owner;cp=P/f'components-{i:02}.json';cp.write_text(json.dumps(components,indent=2)+'\n')
 original_image=original/manifest['rows'][0]['frames'][i]['color']['path'];pin(original_image);im=np.asarray(Image.open(original_image).convert('RGBA'))[9:40,490-104:526-104];scope=np.zeros_like(im);scope[:,:,3]=im[:,:,3];sp=P/f'scope-{i:02}.png';Image.fromarray(scope).save(sp)
 rows.append(dict(frame=i,clip_time=original_phase_rows[i]['clip_time'],model=model,components=pin(cp),native=pin(native/f'frame-{i:02}-source-window.png'),scope=pin(sp)))
bg=ROOT/'level-editor/library/mission-states/croisement02/resources/df7939d17d06ef4a9a930aeefafb8c9571b9bfc5dd982c2b39f4c04b0e2b58d2.png';pin(bg);bp=P/'background-window.png';Image.open(bg).crop((490,9,526,40)).save(bp)
config=dict(owner=owner,level=pin(ROOT/'level-editor/library/mission-states/croisement02/source/Croisement02.rhp.json'),frames=rows,background=pin(bp),scope='Untouched bounded comparator coverage; source-independent fixed window490,9..526,40.');cf=P/'config.json';cf.write_text(json.dumps(config,indent=2)+'\n');configpin=pin(cf)
old=B/'archer03-04-discrete-delivery-v3/browser-packet-v5';s=(old/'admit.py').read_text().replace('PASS_ACTUAL_PRODUCTION_DISCRETE_LIFECYCLE_PENDING_VISUAL_REVIEW','PASS_CAPTURED_PENDING_FIDELITY_REVIEW').replace('PASS_RUNTIME_PENDING_VISUAL_REVIEW','PASS_CAPTURED_PENDING_FIDELITY_REVIEW');(P/'admit.py').write_text(s);shutil.copyfile(old/'exclusive_pool.py',P/'exclusive_pool.py')
for base in [ROOT/'level-editor/app/src',ROOT/'level-editor/shared/src']:
 for p in base.rglob('*'):
  if p.is_file():pin(p)
for name in ['extraction_context_browser_v6.ts','run_extraction_context_browser_v6.mjs','extraction_vite_config.mjs','check_extraction_module_closure_v6.mjs','prepare_extraction_browser_v6.py']:pin(S/name)
for name in ['admit.py','exclusive_pool.py']:pin(P/name)
pin(ROOT/'level-editor/app/tests/cdp.mjs')
request=dict(status='ROOT_ONLY_PREPARED_NOT_EXECUTED',root=str(ROOT),module=str(S/'extraction_context_browser_v6.ts'),runner=str(S/'run_extraction_context_browser_v6.mjs'),config=configpin,pins=pins,authoritative_pool='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots',resource_guards=dict(minimum_available_ram_bytes=6*1024**3,minimum_free_disk_bytes=10*1024**3),expected_occurrences=14,expected_captures=45,scope='Three actualGPU depth witnesses plus14 full/isolated/extracted source captures. Capture completion is not fidelity PASS; inspect runtime qualification and differences.')
(P/'browser-request.json').write_text(json.dumps(request,indent=2)+'\n');print(P,len(pins))

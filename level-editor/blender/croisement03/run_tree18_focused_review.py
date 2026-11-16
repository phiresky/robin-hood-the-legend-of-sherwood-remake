"""Hash-pinned saved-model diagnostics through the existing shared FIFO."""
import hashlib, importlib.util, json, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'level-editor/work/active/croisement03/recovery-oct12-v1'
MODEL=BASE/'tree18-interior-capped-v13/model.glb'
RECIPE=ROOT/'level-editor/blender/croisement03/render_tree18_depth_review.py'
ADMISSION=BASE/'shared_admission.py'
EXPECTED={MODEL:'5e85a158681bfeeff8cecc24b526168d992fdd3e5f024e2095d13947e3fa0f8d',RECIPE:'c2ee0d50f04e894eb230fa9efb19fec2ac079b702712b854f4f541cd6cbbbbb3',ADMISSION:'eb96f5fe1f33b64e49d10dc16c985ab032cec7adbe84ae082f41f83f63827164'}
def verify():
 for p,h in EXPECTED.items():
  assert hashlib.sha256(p.read_bytes()).hexdigest()==h,str(p)
verify()
OUT=BASE/'depth-review-v13-framing2-retry1'
EVIDENCE=BASE/'depth-review-v13-framing2-retry1-admission'
assert not OUT.exists()
EVIDENCE.mkdir(exist_ok=False)
(EVIDENCE/'pins.json').write_text(json.dumps({str(p):h for p,h in EXPECTED.items()},indent=2))
spec=importlib.util.spec_from_file_location('admission',ADMISSION);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def record(event,detail):
 row={'event':event,'time':time.time(),'detail':detail}
 with (EVIDENCE/'events.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
 print(json.dumps(row),flush=True)
handles=a.acquire_exclusive(a.POOL,4,a.resources_ready,record)
try:
 verify()
 code=subprocess.call(['/usr/bin/blender','--background','--threads','4','--python',str(RECIPE),'--',str(MODEL),str(OUT)],cwd=ROOT,env={**os.environ,'TREE18_FOCUSED_ADMITTED':'1'},pass_fds=tuple(h.fileno() for h in handles))
 (EVIDENCE/'terminal.json').write_text(json.dumps({'exit_code':code,'model_sha256':EXPECTED[MODEL],'output':str(OUT)}))
finally:
 for h in handles:h.close()
 record('released',{})
sys.exit(code)

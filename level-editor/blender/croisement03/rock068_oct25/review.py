"""Render private repaired rock and check original-camera parity against its source candidate."""
from pathlib import Path
import sys,json,subprocess,numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));from soft_render import render
 r=json.loads((H/'candidates/group-068-v3/build-report.json').read_text());t=r['placement'];tr=[t['dx'],0,t['dy']/np.sin(np.deg2rad(35))];rect=[117,684,256,263];old=render(H/'candidates/group-068-v3/model.glb',rect,translate=tr);new=render(D/'candidate-v4/model.glb',rect,translate=tr)
 if isinstance(old,tuple):old=old[0];new=new[0]
 changed=int(np.any(old!=new,axis=2).sum());assert changed==0,changed
 Image.fromarray(new).save(D/'native-v4.png');(D/'native-parity.json').write_text(json.dumps({'status':'PASS','changed_rgba_pixels':changed,'rect':rect,'scope':'Saved v4 GLB vs v3 source candidate, exact original camera. Historical full-scene ownership check remains v3 evidence; no current full-scene proof claimed.'},indent=2)+'\n')
 job=json.loads((H/'renders/o-068-v3.json').read_text());assert len(job['models'])==1;job['models'][0]['path']=str(D/'candidate-v4/model.glb');job['out']=str(D/'views-v4');(D/'job-v4.json').write_text(json.dumps(job,indent=2)+'\n');subprocess.run([sys.executable,str(H/'tools/orbit_render.py'),str(D/'job-v4.json')],check=True,cwd=WT)
finally:release()

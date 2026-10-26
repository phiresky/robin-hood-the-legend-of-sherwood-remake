"""Identify observed versus inferred surfaces in the held rock candidate."""
from pathlib import Path
import sys,json
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';H=B/'rocks-completion-oct24-v1';O=D/'coarse-rear-v13';sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 job=json.loads((D/'job-v4.json').read_text());job['out']=str(O/'surface-diagnostic');job['models'][0]['path']=str(O/'model.glb');(O/'surface-job.json').write_text(json.dumps(job,indent=2)+'\n');sys.path.insert(0,str(H/'tools'));source=(H/'tools/orbit_render.py').read_text().replace('c = np.array([158, 163, 173.]) * shade[ti]',"c = np.array([160,110,45.] if 'source-ground receiver' in p['node'] else [220,80,80.] if p['cim'] is not None else [60,150,235.]) * shade[ti]").replace("for mode in ('textured', 'solid'):","for mode in ('solid',):").replace('for i in range(8):','for i in [1,5]:');ns={'__file__':str(H/'tools/orbit_render.py'),'__name__':'diagnostic'};exec(compile(source,str(H/'tools/orbit_render.py'),'exec'),ns);ns['main'](str(O/'surface-job.json'))
finally:release()

"""Only two solid diagnostic views and exact native/context comparisons for the plane hypothesis."""
from pathlib import Path
import sys,json,numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';O=D/(sys.argv[1] if len(sys.argv)>1 else 'vector-domain-v9');sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 sys.path.insert(0,str(H/'tools'));import scene_render as sr
 neighbor=D/'canonical-context/3d-assets/croisement03/croisement03-group-078/model.glb';sc=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));tr=lambda aid:next(np.array([p['transform']['dx'],p['transform']['dz']/C,p['transform']['dy']/S]) for p in sc['placements'] if aid in p['assets']);rect=[117,684,256,263];imgs=[]
 for model in [D/'candidate-v4/model.glb',O/'model.glb']:
  sr.scene_items=lambda:[('croisement03-group-068',model,tr('croisement03-group-068')),('croisement03-group-078',neighbor,tr('croisement03-group-078'))];imgs.append(sr.render_scene(rect)[0])
 changed=np.any(imgs[0]!=imgs[1],axis=2);Image.fromarray(imgs[1]).save(O/'native-with078.png');(O/'native-check.json').write_text(json.dumps({'changed_rgba_pixels':int(changed.sum()),'changed_bbox':None if not changed.any() else [int(v) for v in [np.where(changed)[1].min()+117,np.where(changed)[0].min()+684,np.where(changed)[1].max()+117,np.where(changed)[0].max()+684]],'scope':'Current group078 plus candidate; source-camera comparison v4 vs plane hypothesis'},indent=2)+'\n')
 if '--native-only' in sys.argv:raise SystemExit(0)
 job=json.loads((D/'job-v4.json').read_text());job['out']=str(O/'focused-solid');job['models'][0]['path']=str(O/'model.glb');(O/'focused-job.json').write_text(json.dumps(job,indent=2)+'\n')
 source=(H/'tools/orbit_render.py').read_text().replace('c = np.array([158, 163, 173.]) * shade[ti]',"c = np.array([130,100,55.] if 'source-ground receiver' in p['node'] else [158,163,173.]) * shade[ti]").replace("for mode in ('textured', 'solid'):","for mode in ('solid',):").replace('for i in range(8):','for i in [1,5]:')
 # The imported module code defines main; run it without a second process or slot.
 ns={'__file__':str(H/'tools/orbit_render.py'),'__name__':'focused'};exec(compile(source,str(H/'tools/orbit_render.py'),'exec'),ns);ns['main'](str(O/'focused-job.json'))
finally:release()

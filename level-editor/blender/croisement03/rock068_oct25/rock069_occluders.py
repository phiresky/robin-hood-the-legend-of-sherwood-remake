"""Freeze source-camera occluder depths for a solid completion behind the observed stone face."""
from pathlib import Path
import sys,json,numpy as np,hashlib
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'rock069-solid-v24';O.mkdir(exist_ok=True);sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 sys.path.insert(0,str(B/'rocks-completion-oct24-v1/tools'));import scene_render as sr
 scene=json.loads((B/'canonical-snapshot-oct25-v2/croisement03.rhlos-map.json').read_text());S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));items=[]
 for aid,path in [('croisement03-group-068',D/'coarse-rear-v13/model.glb'),('croisement03-group-078',D/'canonical-context/3d-assets/croisement03/croisement03-group-078/model.glb')]:
  p=next(p for p in scene['placements'] if aid in p['assets'])['transform'];items.append((aid,path,np.array([p['dx'],p['dz']/C,p['dy']/S])))
 sr.scene_items=lambda:items;rect=[117,684,256,263];rgba,own,depth,ids=sr.render_scene(rect,hide={'croisement03-group-068':['building-069']});yy,xx=np.indices(own.shape);height=(depth*S-(yy+rect[1]+.5)*C)*C;np.savez_compressed(O/'occluders.npz',rgba=rgba,owner=own,height=height,rect=rect);(O/'occluder-pins.json').write_text(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() for _,p,_ in items},indent=2)+'\n')
finally:release()

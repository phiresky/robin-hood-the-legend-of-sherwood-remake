"""Infer terrain-supported depths without changing source-camera projections."""
from pathlib import Path
import sys,json
import numpy as np
from scipy.optimize import brentq
from scipy.spatial import ConvexHull
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)]
from terrain_triangle_clearance import Terrain
from render_slots import acquire,release
O=D/(sys.argv[2] if len(sys.argv)>2 else 'eighteen-terminal-ray-grounded-oct20-v1');O.mkdir(exist_ok=False)
source=json.loads((D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-terminal-hidden-seed-oct20-v1')/'fit.json').read_text());terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);ray=np.array([0,np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))]);poses=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for p in source['poses']:
  v=np.array(p['vertices']);faces=ConvexHull(v).simplices
  def gap(t):return terrain.clearance(v+ray*t,faces)
  lo=-500;hi=500;assert gap(lo)<0 and gap(hi)>0
  shift=brentq(gap,lo,hi,xtol=1e-5);new=v+ray*shift;q=dict(p,vertices=new.tolist(),center=(np.array(p['center'])+ray*shift).tolist(),camera_ray_shift=float(shift),terrain_clearance=float(gap(shift)));poses.append(q);print(p.get('piece',len(poses)-1),shift,q['terrain_clearance'],flush=True)
 result={'status':'FAILED_TERRAIN_ROOT_RESIDUAL' if any(abs(p['terrain_clearance'])>.001 for p in poses) else 'PRIVATE_RIGID_DEPTH_INFERENCE_REQUIRES_PAIR_AND_TREE_AUDIT','poses':poses,'limitations':['Camera-ray depth inference preserves source projection; inspect every terrain_clearance because terrain-boundary discontinuities can invalidate a scalar root.','Stability, pair collision and foreground-tree ordering remain unverified.','Depths inferred, not native measurements.']};(O/'fit.json').write_text(json.dumps(result,indent=2)+'\n')
finally:release()

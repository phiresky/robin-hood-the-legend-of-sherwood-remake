"""Check all saved rigid motion samples against the hash-pinned bank heightfield."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)]
from terrain_triangle_clearance import Terrain
from render_slots import acquire,release
O=D/sys.argv[1];p=O/'motion.json';m=json.loads(p.read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in src['custom_vertices']];faces=[ConvexHull(v).simplices for v in local];bank=B/'baseline/bank-contact-all-triangles.json';terrain=Terrain(json.loads(bank.read_text())['triangles']);rows=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for sample in m['samples']:
  bodies=[]
  for i,q in enumerate(sample['poses']):
   v=local[i]@np.array(q['rotation']).T+q['center'];uv=v[:,[0,2]];ids=np.flatnonzero(np.all(terrain.hi>=uv.min(0)-1e-9,axis=1)&np.all(terrain.lo<=uv.max(0)+1e-9,axis=1));height=max(0,float(terrain.t[ids,:,1].max()))if len(ids)else 0.;lower=float(v[:,1].min()-height)
   if lower>=-.00001:gap=lower;method='conservative height upper bound'
   else:gap=float(terrain.clearance(v,faces[i]));method='exact triangle projected intersections'
   bodies.append({'piece':i,'clearance_or_lower_bound':gap,'method':method})
  rows.append({'tick':sample['tick'],'bodies':bodies});bad=[b for b in bodies if b['clearance_or_lower_bound']<-.001];print(sample['tick'],'bank failures',bad,flush=True)
  (O/'motion-terrain-checkpoint.json').write_text(json.dumps({'rows':rows},indent=2)+'\n')
 result={'motion_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bank_sha256':hashlib.sha256(bank.read_bytes()).hexdigest(),'status':'TERRAIN_PENETRATION' if any(b['clearance_or_lower_bound']<-.001 for r in rows for b in r['bodies'])else 'NO_SAMPLED_TERRAIN_PENETRATION','rows':rows,'limitations':['All saved ticks checked; between-tick swept contact is a separate check.','Positive clearances do not claim simulator equilibrium.']};(O/'motion-terrain-audit.json').write_text(json.dumps(result,indent=2)+'\n')
finally:release()

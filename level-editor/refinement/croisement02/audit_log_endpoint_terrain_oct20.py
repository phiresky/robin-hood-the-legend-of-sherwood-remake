"""Independent exact terrain check for a candidate with preserved body identities."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)]
from render_slots import acquire,release
from terrain_triangle_clearance import Terrain
p=Path(sys.argv[1]);m=json.loads(p.read_text());terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);rows=[]
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 for i,q in enumerate(m['poses']):
  v=np.array(q['vertices']);gap=float(terrain.clearance(v,ConvexHull(v).simplices));rows.append({'piece':i,'clearance':gap});print(rows[-1],flush=True)
 (p.parent/'terrain-audit.json').write_text(json.dumps({'fit_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':'TERRAIN_PENETRATION' if min(q['clearance']for q in rows)<-.001 else 'NO_TERRAIN_PENETRATION','bodies':rows,'limitations':['Positive bank clearance requires another supporting body; does not certify gravitational equilibrium.']},indent=2)+'\n')
finally:release()

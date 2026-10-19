"""Probe bank branches while retaining the first failing pose's height ceiling."""
from pathlib import Path
import sys,json
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
from terrain_triangle_clearance import Terrain
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'][2]
p=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text())['samples'][1]['poses'][2]
diag=json.loads((D/'source-motion-full-contact-v8-feasibility-diagnosis/infeasible.json').read_text())
height=-diag['minimum'][50]
assert diag['constraint_labels'][50]=={'kind':'height','body':2}
terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles'])
v=(np.array(base['vertices'])-base['center'])@np.array(p['rotation']).T+p['center']
s=np.sin(np.deg2rad(35));c=np.cos(np.deg2rad(35));rows=[]
render_slots.acquire()
try:
 for y in [-32,-16,-8,0,height]:
  for extra in [0,-16,-8,8,16]:
   offset=np.array([0,y,y*c/s+extra]);gap=terrain.clearance(v+offset,base['triangles'])
   rows.append({'offset':offset.tolist(),'native_delta':[0,float(extra*s)],'clearance':gap,'height_limit_preserved':y<=height})
 (D/'source-motion-full-contact-v8-feasibility-diagnosis/bank-branch-probe.json').write_text(json.dumps({'body':2,'tick':3,'height_ceiling_offset':height,'rows':rows},indent=2)+'\n')
 print(json.dumps(rows))
finally:render_slots.release()

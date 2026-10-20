"""Resolve the observed body2/body6 overlap using source-null depth of body6.

This probe retains both rigid rotations, original height bounds, all other body
poses and exact source-camera projection. It checks all body6 pairs and bank.
"""
from pathlib import Path
import argparse,json,sys,ast
import numpy as np
from scipy.spatial import ConvexHull
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1'
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B))
import render_slots
from terrain_triangle_clearance import Terrain
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);args=p.parse_args();assert args.shared_pool.is_dir();render_slots.POOL=args.shared_pool
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];motion=json.loads((D/'depth-tilt-support-validation-v1/motion.json').read_text());initial=json.loads((D/'source-fit-v1/fit.json').read_text())['poses'];terminal=json.loads((D/'root-endpoint-input-oct20-v1/terminal-rigid-contact-v8/export.json').read_text())['poses'];poses=motion['samples'][1]['poses'];vertices=[(np.array(b['vertices'])-b['center'])@np.array(q['rotation']).T+q['center']for b,q in zip(base,poses)];terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles'])
s=np.sin(np.deg2rad(35));c=np.cos(np.deg2rad(35));direction=np.array([0,1,c/s]);index=6;ceiling=min(max(initial[index]['center'][1],terminal[index]['center'][1])+4,initial[index]['center'][1]+1.6);maximum=ceiling-poses[index]['center'][1];heights=np.linspace(-32,maximum,2049);out=D/'coupled-depth-tick003-v1';out.mkdir(exist_ok=True)
render_slots.acquire()
try:
 shapes=[shape(v)for v in vertices];a=shapes[index];all_gaps=[]
 for j,b in enumerate(shapes):
  if j==index:continue
  axes=unique(np.concatenate([a['normals'],b['normals'],np.cross(a['edges'][:,None],b['edges'][None,:]).reshape(-1,3)]));x=a['v']@axes.T;y=b['v']@axes.T;shift=heights[:,None]*(axes@direction)[None,:];gaps=np.maximum(x.min(0)[None,:]+shift-y.max(0)[None,:],y.min(0)[None,:]-x.max(0)[None,:]-shift).max(1);all_gaps.append(gaps)
 worst=np.min(all_gaps,axis=0);candidates=np.flatnonzero(worst>=.001);candidates=sorted(candidates,key=lambda i:abs(heights[i]));best=None;bank_checks=[]
 for i in candidates:
  h=float(heights[i]);v=vertices[index]+h*direction;clearance=terrain.clearance(v,base[index]['triangles']);bank_checks.append({'height_offset':h,'bank':clearance})
  if clearance>=.001:
   best={'height_offset':h,'center':(np.array(poses[index]['center'])+h*direction).tolist(),'bank_clearance':clearance,'minimum_pair_gap':float(worst[i]),'projection_delta':[0,float((-c*direction[1]+s*direction[2])*h)]};break
 report={'tick':3,'moving_body':6,'coupled_body':2,'absolute_and_temporal_center_ceiling':ceiling,'range':[-32,float(maximum)],'tested':len(heights),'pair_feasible_samples':len(candidates),'bank_checks':bank_checks,'best':best,'best_possible_pair_gap':float(worst.max()),'limits':['Only body6 depth changes; corrected body2 and all remaining poses fixed.','Source-null translation does not prove individual visible material ownership.','Other inherited pair/bank defects and continuous motion remain unqualified.']};(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
finally:render_slots.release()

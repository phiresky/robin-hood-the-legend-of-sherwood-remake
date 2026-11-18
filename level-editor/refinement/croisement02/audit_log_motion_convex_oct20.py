"""Audit persistent rigid transforms and convex intersections at every sampled tick."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import linprog
from scipy.spatial.transform import Rotation
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/sys.argv[1];motion=json.loads((O/'motion.json').read_text());original=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());vs=[np.array(v)for v in original['custom_vertices']];centers=[v.mean(0)for v in vs];local=[v-c for v,c in zip(vs,centers)];hulls=[ConvexHull(v)for v in local];rows=[];previous=None;max_translation=0.;max_angle=0.;max_orthogonality=0.
factor=int(sys.argv[2]) if len(sys.argv)>2 else 1
samples=motion['samples']
if factor>1:
 dense=[]
 for left,right in zip(samples,samples[1:]):
  for step in range(factor):
   u=step/factor;poses=[]
   for a,b in zip(left['poses'],right['poses']):
    ra=np.array(a['rotation']);rb=np.array(b['rotation']);rot=ra@Rotation.from_rotvec(Rotation.from_matrix(ra.T@rb).as_rotvec()*u).as_matrix();center=np.array(a['center'])*(1-u)+np.array(b['center'])*u;poses.append(dict(a,center=center.tolist(),rotation=rot.tolist()))
   dense.append({'tick':left['tick']+u*(right['tick']-left['tick']),'poses':poses})
 dense.append(samples[-1]);samples=dense
for sample in samples:
 poses=sample['poses'];assert [p['piece']for p in poses]==list(range(18));world=[];equations=[]
 for i,p in enumerate(poses):
  rot=np.array(p['rotation']);c=np.array(p['center']);max_orthogonality=max(max_orthogonality,float(np.max(abs(rot.T@rot-np.eye(3)))));assert np.linalg.det(rot)>.99999;v=local[i]@rot.T+c;world.append(v);n=hulls[i].equations[:,:3]@rot.T;d=hulls[i].equations[:,3]-n@c;equations.append((n,d))
  if previous is not None:
   max_translation=max(max_translation,float(np.linalg.norm(c-previous[i]['center'])));delta=rot@np.array(previous[i]['rotation']).T;max_angle=max(max_angle,float(np.linalg.norm(Rotation.from_matrix(delta).as_rotvec())))
 collisions=[]
 for i in range(18):
  for j in range(i):
   if np.any(world[i].max(0)<world[j].min(0)-1e-6)or np.any(world[j].max(0)<world[i].min(0)-1e-6):continue
   ni,di=equations[i];nj,dj=equations[j]
   if np.any((world[j]@ni.T+di).min(0)>1e-6)or np.any((world[i]@nj.T+dj).min(0)>1e-6):continue
   n=np.concatenate([ni,nj]);d=np.r_[di,dj];anchor=(np.array(poses[i]['center'])+poses[j]['center'])/2
   lp=linprog([0,0,0,-1],A_ub=np.c_[n,np.ones(len(n))],b_ub=-d-n@anchor,bounds=[(None,None)]*3+[(0,None)],method='highs')
   if lp.success and lp.x[3]>.001:collisions.append({'pair':[j,i],'intersection_ball_radius':float(lp.x[3]),'witness_world':(lp.x[:3]+anchor).tolist()})
   elif not lp.success and lp.status!=2:raise RuntimeError(lp.message)
 row={'tick':sample['tick'],'collisions':collisions,'minimum_vertex_height':float(min(v[:,1].min()for v in world))};rows.append(row);previous=poses;print(sample['tick'],'collisions',len(collisions),'max radius',max([0]+[r['intersection_ball_radius']for r in collisions]),flush=True)
result={'motion_sha256':hashlib.sha256((O/'motion.json').read_bytes()).hexdigest(),'status':'SAMPLED_INTERSECTIONS' if any(r['collisions']for r in rows)else 'SAMPLED_CONVEX_NONINTERSECTION','rows':rows,'max_center_step':max_translation,'max_rotation_step_degrees':float(np.rad2deg(max_angle)),'max_rotation_orthogonality_error':max_orthogonality,'limitations':['Every sampled tick checked; between-tick swept volume still requires validation.','Only implicit zero-height ground is reported here; exact bank triangles need their own audit.','LP radius measures an interior intersection ball, not separating-axis penetration depth.']};(O/(f'motion-convex-audit-subdiv{factor}.json' if factor>1 else 'motion-convex-audit.json')).write_text(json.dumps(result,indent=2)+'\n')

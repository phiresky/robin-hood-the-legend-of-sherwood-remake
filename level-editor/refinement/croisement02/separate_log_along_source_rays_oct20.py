"""Separate persistent solids along source rays, preserving projected vertices."""
from pathlib import Path
import json,sys
import numpy as np
from scipy.spatial import ConvexHull
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-terminal-ray-separated-oct20-v1');O.mkdir(exist_ok=False);m=json.loads((D/'eighteen-terminal-ray-grounded-oct20-v1/fit.json').read_text());vs=[np.array(p['vertices'])for p in m['poses']];ray=np.array([0,np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))]);ns=[];es=[]
for v in vs:
 h=ConvexHull(v);t=v[h.simplices];e=np.concatenate([t[:,1]-t[:,0],t[:,2]-t[:,1],t[:,0]-t[:,2]]);e/=np.linalg.norm(e,axis=1)[:,None];es.append(np.unique(np.round(e,8),axis=0));ns.append(h.equations[:,:3])
placed={};offset={};supports={}
order=sorted(range(18),key=lambda i:vs[i].mean(0)@ray)
last=int(sys.argv[2]) if len(sys.argv)>2 else None
if last is not None:order.remove(last);order.append(last)
for i in order:
 intervals=[]
 for j,w in placed.items():
  c=np.cross(es[i][:,None,:],es[j][None,:,:]).reshape(-1,3);lens=np.linalg.norm(c,axis=1);c=c[lens>1e-9]/lens[lens>1e-9,None];a=np.concatenate([ns[i],ns[j],c]);x=vs[i]@a.T;y=w@a.T;lo=y.min(0)-x.max(0);hi=y.max(0)-x.min(0);speed=a@ray;still=abs(speed)<1e-9
  if np.any((lo[still]>1e-7)|(hi[still]<-1e-7)):continue
  lower=lo[~still]/speed[~still];upper=hi[~still]/speed[~still];start=float(np.minimum(lower,upper).max());end=float(np.maximum(lower,upper).min())
  if start<=end:intervals.append((start,end,j))
 shift=0.;support='terrain candidate; see root-residual validation'
 for start,end,j in sorted(intervals):
  if (start-.001<=shift<=end+.001) or (i==last and end>=shift):shift=end+.002;support=j
 offset[i]=shift;supports[i]=support;placed[i]=vs[i]+ray*shift;print(i,shift,support,flush=True)
poses=[dict(p,center=(np.array(p['center'])+ray*offset[i]).tolist(),vertices=placed[i].tolist(),separation_ray_shift=offset[i],contact_candidate=supports[i])for i,p in enumerate(m['poses'])]
(O/'fit.json').write_text(json.dumps({'status':'PRIVATE_RIGID_RAY_SEPARATION_UNVERIFIED_SUPPORT','poses':poses,'limitations':['Source-camera projected vertices preserved exactly.','A last-support override infers that named log rests on preceding solids; check exact bank clearance afterward.','Pair audit, actual tree depth, terrain and gravitational stability must be checked.','Not a motion or endpoint approval.']},indent=2)+'\n')

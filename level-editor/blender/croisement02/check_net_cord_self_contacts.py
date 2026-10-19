"""Screen saved cord triangles for nonadjacent, noncoplanar intersections."""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
p=argparse.ArgumentParser();p.add_argument('base',type=Path);a=p.parse_args();B=a.base;sys.path.insert(0,str(B));from native_pose_v62 import NativePose

def intersections(v,f):
 t=v[f];c=t.mean(1);radius=np.linalg.norm(t-c[:,None,:],axis=2).max(1)
 pairs=cKDTree(c).query_pairs(2*radius.max(),output_type='ndarray')
 if not len(pairs):return []
 ia,ib=pairs.T; shared=(f[ia,:,None]==f[ib,None,:]).any(axis=(1,2));good=~shared
 good&=(np.minimum(t[ia].max(1),t[ib].max(1))>=np.maximum(t[ia].min(1),t[ib].min(1))-1e-9).all(1)
 pairs=pairs[good];hits=np.zeros(len(pairs),bool)
 for reverse in [False,True]:
  x,y=(t[pairs[:,1]],t[pairs[:,0]])if reverse else(t[pairs[:,0]],t[pairs[:,1]])
  e1=y[:,1]-y[:,0];e2=y[:,2]-y[:,0]
  for k in range(3):
   origin=x[:,k];direction=x[:,(k+1)%3]-origin;h=np.cross(direction,e2);det=np.einsum('ij,ij->i',e1,h);valid=abs(det)>1e-10;inv=np.divide(1,det,out=np.zeros_like(det),where=valid);s=origin-y[:,0];u=inv*np.einsum('ij,ij->i',s,h);q=np.cross(s,e1);vv=inv*np.einsum('ij,ij->i',direction,q);dist=inv*np.einsum('ij,ij->i',e2,q)
   hits|=valid&(u>1e-7)&(vv>1e-7)&(u+vv<1-1e-7)&(dist>1e-7)&(dist<1-1e-7)
 return pairs[hits].tolist()
rows=[]
for key in ['piege01e','piege01i']:
 models=[NativePose(B/'motion-candidate-v65/transition'/(key+'.glb')),NativePose(B/'motion-candidate-v67'/(key+'.glb'))]
 for tick in [0,.5,.75,2,4,6]:
  result=[]
  for m in models:
   rr,_=m.sample(tick);row=next(r for r in rr if r['name']in['Empty bag hanging cord','Bag hanging cord']);result.append(intersections(row['vertices'],row['faces']))
  before=set(map(tuple,result[0]));after=set(map(tuple,result[1]));r=dict(family=key,tick=tick,baseline_pairs=len(before),candidate_pairs=len(after),introduced_pairs=[list(x)for x in sorted(after-before)]);rows.append(r);print(r,flush=True)
out=B/'motion-candidate-v67/nonadjacent-cord-contact-screen.json';out.write_text(json.dumps(dict(status='SELECTED_POSE_INTERSECTION_SCREEN',results=rows,limitations=['Coplanar overlap and adjacent triangles are excluded; this is not a continuous collision certificate.','Bag/tree/other-cord contacts remain separate.']),indent=2)+'\n')

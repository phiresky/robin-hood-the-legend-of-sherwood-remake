"""Infer collision corrections with a strong source-camera and continuity cost."""
from pathlib import Path
import json,sys
import numpy as np
from scipy.optimize import minimize,LinearConstraint,linprog
from scipy.spatial import ConvexHull
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-native-separated-oct20-v1');O.mkdir(exist_ok=False);m=json.loads((D/'eighteen-native-progress-oct20-v2/motion.json').read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in src['custom_vertices']];hulls=[ConvexHull(v)for v in local];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);ray=np.array([0,S,C]);H=50*P.T@P+.5*np.eye(3);Hi=np.linalg.inv(H);samples=[];reports=[];previous_offset=np.zeros((18,3));previous_centers=None
for sample in m['samples']:
 tick=sample['tick'];poses=sample['poses'];centers=np.array([p['center']for p in poses]);vs=[v@np.array(p['rotation']).T+p['center']for v,p in zip(local,poses)];normals=[h.equations[:,:3]@np.array(p['rotation']).T for h,p in zip(hulls,poses)];offset=previous_offset.copy();constraints=[];minimum=[];limit=80*np.sin(np.pi*tick/87);bounds=[]
 for i in range(18):
  for k in range(3):
   lo=-limit;hi=limit
   if previous_centers is not None:lo=max(lo,previous_centers[i,k]-8-centers[i,k]);hi=min(hi,previous_centers[i,k]+8-centers[i,k])
   if lo>hi+1e-8:raise RuntimeError(f'No continuity bound at {tick}/{i}/{k}: {lo}/{hi}')
   bounds.append((lo,hi))
 offset=np.clip(offset,np.array(bounds)[:,0].reshape(18,3),np.array(bounds)[:,1].reshape(18,3))
 for i,v in enumerate(vs):
  row=np.zeros((18,3));row[i,1]=1;constraints.append(row.ravel());minimum.append(-v[:,1].min())
 iterations=[]
 for iteration in range(16):
  added=0;worst=0.
  for i in range(18):
   for j in range(i):
    x=vs[i]+offset[i];y=vs[j]+offset[j]
    if np.any(x.max(0)<y.min(0)-.002)or np.any(y.max(0)<x.min(0)-.002):continue
    a=np.concatenate([normals[i],normals[j],np.eye(3),[ray]]);direction=(x.mean(0)-y.mean(0))@a.T;a=np.where((direction>=0)[:,None],a,-a);gap=(x@a.T).min(0)-(y@a.T).max(0)
    if gap.max()>=-.00001:continue
    cost=(.002-gap)**2/(np.einsum('bi,ij,bj->b',a,Hi,a) if len(sys.argv)<3 or sys.argv[2]!='shortest' else 1);k=int(cost.argmin());n=a[k];row=np.zeros((18,3));row[i]=n;row[j]=-n;constraints.append(row.ravel());minimum.append(.002-float(gap[k])+n@(offset[i]-offset[j]));added+=1;worst=min(worst,float(gap.max()))
  iterations.append({'iteration':iteration,'new_pair_constraints':added,'worst_candidate_axis_gap':worst})
  if not added and all((v+offset[i])[:,1].min()>=-.00001 for i,v in enumerate(vs)):break
  A=np.array(constraints);b=np.array(minimum);feasible=linprog(np.zeros(54),A_ub=-A,b_ub=-b,bounds=bounds,method='highs')
  if not feasible.success:
   (O/'failure.json').write_text(json.dumps({'tick':tick,'iteration':iteration,'message':feasible.message,'completed_ticks':len(samples)},indent=2)+'\n');raise RuntimeError(f'Tick {tick}: {feasible.message}')
  def loss(z):
   q=z.reshape(18,3);return float(np.einsum('bi,ij,bj->',q,H,q)+.1*np.sum((q-previous_offset)**2))
  def jac(z):
   q=z.reshape(18,3);return (2*q@H+.2*(q-previous_offset)).ravel()
  r=minimize(loss,feasible.x,jac=jac,method='SLSQP',constraints=[LinearConstraint(A,b,np.inf)],bounds=bounds,options={'maxiter':150,'ftol':1e-7});assert np.min(A@r.x-b)>-1e-5,r.message;offset=r.x.reshape(18,3)
 else:raise RuntimeError(f'Unresolved iteration bound at {tick}')
 newposes=[dict(p,center=(centers[i]+offset[i]).tolist(),camera_collision_correction=offset[i].tolist())for i,p in enumerate(poses)];samples.append({'tick':tick,'poses':newposes});reports.append({'tick':tick,'iterations':iterations,'max_source_camera_shift':float(np.linalg.norm(offset@P.T,axis=1).max()),'max_world_shift':float(np.linalg.norm(offset,axis=1).max())});previous_offset=offset;previous_centers=centers+offset;print(reports[-1],flush=True)
 (O/'checkpoint.json').write_text(json.dumps({'samples':samples,'reports':reports},indent=2)+'\n')
m['samples']=samples;m['status']='PRIVATE_SEPARATED_MOTION_REQUIRES_EXACT_CONVEX_BANK_SOURCE_AUDITS';m['collision_correction_reports']=reports;m['limitations'].append('Corrections preserve exact solids but may shift source projection; exact bank and between-tick audits remain required.');(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')

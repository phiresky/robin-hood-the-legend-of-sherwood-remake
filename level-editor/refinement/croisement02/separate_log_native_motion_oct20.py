"""Infer collision corrections with a strong source-camera and continuity cost."""
from pathlib import Path
import json,sys,hashlib
import numpy as np
from scipy.optimize import minimize,LinearConstraint,linprog
from scipy.spatial import ConvexHull
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/(sys.argv[1] if len(sys.argv)>1 else 'eighteen-native-separated-oct20-v1');O.mkdir(exist_ok=False);m=json.loads((D/(sys.argv[3] if len(sys.argv)>3 else 'eighteen-native-progress-oct20-v2')/'motion.json').read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in src['custom_vertices']];hulls=[ConvexHull(v)for v in local];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));P=np.array([[1,0,0],[0,-C,S]]);ray=np.array([0,S,C]);H=50*P.T@P+.5*np.eye(3);Hi=np.linalg.inv(H);samples=[];reports=[];previous_offset=np.zeros((18,3));previous_centers=None
bank_mode=len(sys.argv)>4 and sys.argv[4]=='bank'
previous_tick=None
previous_world=None
previous_normals=None
interval_mode=len(sys.argv)>4 and sys.argv[4]=="interval"
input_name=sys.argv[3] if len(sys.argv)>3 else 'eighteen-native-progress-oct20-v2'
m['collision_correction_input']={'name':input_name,'sha256':hashlib.sha256((D/input_name/'motion.json').read_bytes()).hexdigest(),'axis_mode':sys.argv[2] if len(sys.argv)>2 else 'camera_weighted','bank_mode':bank_mode,'clearance_amplitude':.15 if bank_mode else .002}
if bank_mode:
 R=Path.cwd();B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)]
 from terrain_triangle_clearance import Terrain
 from render_slots import acquire,release
 terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles'])
 acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
 def bank_gap(v,i):
  uv=v[:,[0,2]];ids=np.flatnonzero(np.all(terrain.hi>=uv.min(0)-1e-9,axis=1)&np.all(terrain.lo<=uv.max(0)+1e-9,axis=1));height=max(0,float(terrain.t[ids,:,1].max()))if len(ids)else 0.;lower=float(v[:,1].min()-height)
  return lower if lower>=-.00001 else float(terrain.clearance(v,hulls[i].simplices))
if len(sys.argv)>5:
 checkpoint=json.loads((D/sys.argv[5]/'checkpoint.json').read_text());samples=checkpoint['samples'];reports=checkpoint['reports'];last=samples[-1];previous_tick=last['tick'];previous_centers=np.array([p['center']for p in last['poses']]);previous_offset=np.array([p['camera_collision_correction']for p in last['poses']]);previous_world=[v@np.array(p['rotation']).T+p['center']for v,p in zip(local,last['poses'])];previous_normals=[h.equations[:,:3]@np.array(p['rotation']).T for h,p in zip(hulls,last['poses'])]
for sample in m['samples'][len(samples):]:
 tick=sample['tick'];poses=sample['poses'];centers=np.array([p['center']for p in poses]);vs=[v@np.array(p['rotation']).T+p['center']for v,p in zip(local,poses)];normals=[h.equations[:,:3]@np.array(p['rotation']).T for h,p in zip(hulls,poses)];offset=previous_offset.copy();base_constraints=[];base_minimum=[];pair_constraints={};limit=(160 if bank_mode else 80)*np.sin(np.pi*tick/87);bounds=[];step_limit=16*(tick-previous_tick if previous_tick is not None else 1);clearance=(.15 if bank_mode else .02 if interval_mode else .002)*np.sin(np.pi*tick/87)
 for i in range(18):
  for k in range(3):
   lo=-limit;hi=limit
   if previous_centers is not None:lo=max(lo,previous_centers[i,k]-step_limit-centers[i,k]);hi=min(hi,previous_centers[i,k]+step_limit-centers[i,k])
   if lo>hi+1e-8:raise RuntimeError(f'No continuity bound at {tick}/{i}/{k}: {lo}/{hi}')
   bounds.append((lo,hi))
 offset=np.clip(offset,np.array(bounds)[:,0].reshape(18,3),np.array(bounds)[:,1].reshape(18,3))
 for i,v in enumerate(vs):
  row=np.zeros((18,3));row[i,1]=1;base_constraints.append(row.ravel());base_minimum.append(-v[:,1].min())
 iterations=[]
 for iteration in range(16):
  added=0;worst=0.;bank_added=0
  if bank_mode:
   for i,v in enumerate(vs):
    gap_bank=bank_gap(v+offset[i],i)
    if gap_bank<-.0001:
     base_minimum[i]=max(base_minimum[i],offset[i,1]-gap_bank+.002);bank_added+=1
  for i in range(18):
   for j in range(i):
    x=vs[i]+offset[i];y=vs[j]+offset[j]
    if np.any(x.max(0)<y.min(0)-clearance)or np.any(y.max(0)<x.min(0)-clearance):continue
    a=np.concatenate([normals[i],normals[j],np.eye(3),[ray]]);direction=(x.mean(0)-y.mean(0))@a.T;a=np.where((direction>=0)[:,None],a,-a);gap=(x@a.T).min(0)-(y@a.T).max(0)
    if gap.max()>=clearance-1e-5:continue
    ni=normals[i];nj=normals[j];di=hulls[i].equations[:,3]-ni@(centers[i]+offset[i]);dj=hulls[j].equations[:,3]-nj@(centers[j]+offset[j]);n_all=np.concatenate([ni,nj]);d_all=np.r_[di,dj];anchor=(centers[i]+offset[i]+centers[j]+offset[j])/2
    intersection=linprog([0,0,0,-1],A_ub=np.c_[n_all,np.ones(len(n_all))],b_ub=-d_all-n_all@anchor,bounds=[(None,None)]*4,method='highs')
    assert intersection.success,intersection.message
    threshold=-clearance/2 if clearance>=.0001 else .00001
    if intersection.x[3]<=threshold:continue
    cost=(clearance-gap)**2/(np.einsum('bi,ij,bj->b',a,Hi,a) if len(sys.argv)<3 or sys.argv[2]!='shortest' else 1);k=int(cost.argmin());n=a[k];row=np.zeros((18,3));row[i]=n;row[j]=-n;pair_constraints[j,i]=(row.ravel(),clearance-float(gap[k])+n@(offset[i]-offset[j]));added+=1;worst=min(worst,float(gap.max()))
  if interval_mode and previous_world is not None:
   for i in range(18):
    for j in range(i):
     x=vs[i]+offset[i];y=vs[j]+offset[j];px=previous_world[i];py=previous_world[j]
     if np.any(np.maximum(x.max(0),px.max(0))<np.minimum(y.min(0),py.min(0))-clearance)or np.any(np.maximum(y.max(0),py.max(0))<np.minimum(x.min(0),px.min(0))-clearance):continue
     axes=np.concatenate([normals[i],normals[j],previous_normals[i],previous_normals[j],np.eye(3),[ray]]);direction=(px.mean(0)-py.mean(0))@axes.T;axes=np.where((direction>=0)[:,None],axes,-axes);pg=(px@axes.T).min(0)-(py@axes.T).max(0);cg=(x@axes.T).min(0)-(y@axes.T).max(0)
     if np.any((pg>=-1e-5)&(cg>=clearance-1e-5)):continue
     valid=pg>=-1e-5
     if not valid.any() or tick==87:
      ei=np.array([px[b]-px[a]for face in hulls[i].simplices for a,b in zip(face,np.roll(face,1))]);ej=np.array([py[b]-py[a]for face in hulls[j].simplices for a,b in zip(face,np.roll(face,1))]);cross=np.cross(ei[:,None,:],ej[None,:,:]).reshape(-1,3);length=np.linalg.norm(cross,axis=1);cross=cross[length>1e-7]/length[length>1e-7,None];cross=np.where((((px.mean(0)-py.mean(0))@cross.T)>=0)[:,None],cross,-cross);axes=np.concatenate([axes,cross]);pg=(px@axes.T).min(0)-(py@axes.T).max(0);cg=(x@axes.T).min(0)-(y@axes.T).max(0);valid=pg>=-1e-5
     assert valid.any(),(tick,i,j,'previous separator absent')
     if np.any(valid&(cg>=clearance-1e-5)):continue
     ids=np.flatnonzero(valid);k=ids[np.argmin((clearance-cg[ids])**2/np.einsum('bi,ij,bj->b',axes[ids],Hi,axes[ids]))];n=axes[k];row=np.zeros((18,3));row[i]=n;row[j]=-n;pair_constraints[j,i]=(row.ravel(),clearance-float(cg[k])+n@(offset[i]-offset[j]));added+=1
  iterations.append({'iteration':iteration,'new_pair_constraints':added,'new_bank_constraints':bank_added,'worst_candidate_axis_gap':worst})
  if not added and not bank_added and all((v+offset[i])[:,1].min()>=-.00001 for i,v in enumerate(vs)):break
  constraints=base_constraints+[q[0]for q in pair_constraints.values()];minimum=base_minimum+[q[1]for q in pair_constraints.values()];A=np.array(constraints);b=np.array(minimum);feasible=linprog(np.zeros(54),A_ub=-A,b_ub=-b,bounds=bounds,method='highs')
  if not feasible.success:
   (O/'failure.json').write_text(json.dumps({'tick':tick,'iteration':iteration,'message':feasible.message,'completed_ticks':len(samples)},indent=2)+'\n');raise RuntimeError(f'Tick {tick}: {feasible.message}')
  def loss(z):
   q=z.reshape(18,3);return float(np.einsum('bi,ij,bj->',q,H,q)+.1*np.sum((q-previous_offset)**2))
  def jac(z):
   q=z.reshape(18,3);return (2*q@H+.2*(q-previous_offset)).ravel()
  r=minimize(loss,feasible.x,jac=jac,method='SLSQP',constraints=[LinearConstraint(A,b,np.inf)],bounds=bounds,options={'maxiter':150,'ftol':1e-7});assert np.min(A@r.x-b)>-1e-5,r.message;offset=r.x.reshape(18,3)
 else:
  (O/'failure.json').write_text(json.dumps({'tick':tick,'reason':'iteration bound','iterations':iterations,'offset':offset.tolist()},indent=2)+'\n');raise RuntimeError(f'Unresolved iteration bound at {tick}')
 newposes=[dict(p,center=(centers[i]+offset[i]).tolist(),camera_collision_correction=offset[i].tolist())for i,p in enumerate(poses)];samples.append({'tick':tick,'poses':newposes});reports.append({'tick':tick,'iterations':iterations,'max_source_camera_shift':float(np.linalg.norm(offset@P.T,axis=1).max()),'max_world_shift':float(np.linalg.norm(offset,axis=1).max())});previous_offset=offset;previous_centers=centers+offset;previous_tick=tick;previous_world=[v+offset[i]for i,v in enumerate(vs)];previous_normals=normals;print(reports[-1],flush=True)
 (O/'checkpoint.json').write_text(json.dumps({'samples':samples,'reports':reports},indent=2)+'\n')
m['samples']=samples;m['status']='PRIVATE_SEPARATED_MOTION_REQUIRES_EXACT_CONVEX_BANK_SOURCE_AUDITS';m['collision_correction_reports']=reports;m['limitations'].append('Corrections preserve exact solids but may shift source projection; exact bank and between-tick audits remain required.');(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')

if bank_mode:release()

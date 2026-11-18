"""Fit rigid paths jointly while retaining the reference sequence's separating planes."""
from pathlib import Path
import sys,json,hashlib,time
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/(sys.argv[1] if len(sys.argv)>1 else 'native-visible-global-separated-oct21-v3');O.mkdir(exist_ok=False);refpath=D/'eighteen-native-shared-banklift-oct20-v2/motion.json';fitpath=D/(sys.argv[2] if len(sys.argv)>2 else 'native-visible-relative-fit-oct20-v3')/'motion.json';ref=json.loads(refpath.read_text());fit=json.loads(fitpath.read_text());source=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in source['custom_vertices']];hulls=[ConvexHull(v)for v in local];times=np.array([s['tick']for s in ref['samples']]);centers=np.array([[p['center']for p in s['poses']]for s in ref['samples']]);desired=np.array([[p['center']for p in s['poses']]for s in fit['samples']]);rot=np.array([[p['rotation']for p in s['poses']]for s in ref['samples']]);assert np.max(abs(rot-np.array([[p['rotation']for p in s['poses']]for s in fit['samples']])))<1e-10
screen_limit=float(sys.argv[3]) if len(sys.argv)>3 else 25.;S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));Q=np.array([[1,0,0],[0,-C,S],[0,S,C]]);target=(desired-centers)@Q;K=len(times);N=K*18*3;NS=(K-1)*18*3;NV=2*N+NS;cost=np.r_[np.zeros(N),np.tile([50.,50.,.5],K*18),np.tile([5.,5.,.1],(K-1)*18)];bounds=[]
for t in times:
 for i in range(18):bounds.extend([(0,0)]*3 if t in (0,87)else[(-screen_limit,screen_limit),(-screen_limit,screen_limit),(-120*np.sin(np.pi*t/87),120*np.sin(np.pi*t/87))])
bounds.extend([(0,None)]*(N+NS));rr=[];cc=[];vv=[];rhs=[]
def constraint(indices,values,b):
 row=len(rhs);rr.extend([row]*len(indices));cc.extend(indices);vv.extend(values);rhs.append(float(b))
for i,want in enumerate(target.ravel()):
 constraint([i,N+i],[1,-1],want);constraint([i,N+i],[-1,-1],-want)
for k in range(K-1):
 for i in range(54):
  a=k*54+i;b=(k+1)*54+i;s=2*N+k*54+i;constraint([b,a,s],[1,-1,-1],0);constraint([b,a,s],[-1,1,-1],0)
world=[[local[i]@rot[k,i].T+centers[k,i]for i in range(18)]for k in range(K)];normals=[[hulls[i].equations[:,:3]@rot[k,i].T for i in range(18)]for k in range(K)];edges=[]
for v,h in zip(local,hulls):
 e=np.array([v[b]-v[a]for face in h.simplices for a,b in zip(face,np.roll(face,1))]);e=e[np.linalg.norm(e,axis=1)>1e-10];e/=np.linalg.norm(e,axis=1)[:,None];edges.append(np.unique(np.round(e,10),axis=0))
adaptive_records=[]
def subdivide_pair(k,i,j,u0,u1,depth=0):
 states=[]
 for u in (u0,u1):
  entry={}
  for body in (i,j):
   r=rot[k,body]@Rotation.from_rotvec(Rotation.from_matrix(rot[k,body].T@rot[k+1,body]).as_rotvec()*u).as_matrix();c=centers[k,body]*(1-u)+centers[k+1,body]*u;entry[body]=(r,c,local[body]@r.T+c)
  states.append(entry)
 axes=np.concatenate([hulls[body].equations[:,:3]@entry[body][0].T for entry in states for body in (i,j)]+[Q.T]);direction=(states[0][i][1]-states[0][j][1])@axes.T;axes=np.where((direction>=0)[:,None],axes,-axes)
 def gaps(a):return np.stack([(entry[i][2]@a.T).min(0)-(entry[j][2]@a.T).max(0)for entry in states])
 gs=gaps(axes);mins=gs.min(0)
 if mins.max()<-1e-6:
  ea=edges[i]@states[0][i][0].T;eb=edges[j]@states[0][j][0].T;a=np.cross(ea[:,None,:],eb[None,:,:]).reshape(-1,3);length=np.linalg.norm(a,axis=1);a=a[length>1e-7]/length[length>1e-7,None];a=np.where((((states[0][i][1]-states[0][j][1])@a.T)>=0)[:,None],a,-a);axes=np.concatenate([axes,a]);gs=gaps(axes);mins=gs.min(0)
 if mins.max()<-.001:
  if depth>=14:raise RuntimeError(f'Adaptive reference separator unresolved {times[k]}/{i}/{j}/{u0}/{u1}: {mins.max()}')
  mid=(u0+u1)/2;subdivide_pair(k,i,j,u0,mid,depth+1);subdivide_pair(k,i,j,mid,u1,depth+1);return
 valid=np.flatnonzero(mins>=min(.0001,float(mins.max())-1e-8));index=valid[int(np.argmax(np.abs(axes[valid]@Q[:,2])+.01*np.minimum(mins[valid],5)))];coef=axes[index]@Q;margin=min(.0001,float(mins[index])-1e-7)
 for side,u in enumerate((u0,u1)):
  indices=[];values=[]
  for t,factor in ((k,1-u),(k+1,u)):
   for body,sign in ((i,-1),(j,1)):
    indices.extend(range(t*54+body*3,t*54+body*3+3));values.extend(sign*factor*coef)
  constraint(indices,values,gs[side,index]-margin)
 adaptive_records.append({'tick':float(times[k]),'pair':[j,i],'fraction':[u0,u1],'depth':depth,'reference_gap':float(mins[index])})
minimum_gap=float('inf');cross_count=0
for k in range(K-1):
 for i in range(18):
  for j in range(i):
   axes=np.concatenate([normals[k][i],normals[k][j],normals[k+1][i],normals[k+1][j],Q.T]);direction=(centers[k,i]-centers[k,j])@axes.T;axes=np.where((direction>=0)[:,None],axes,-axes)
   def gaps(a):return np.stack([(world[t][i]@a.T).min(0)-(world[t][j]@a.T).max(0)for t in (k,k+1)])
   gs=gaps(axes);mins=gs.min(0)
   if mins.max()<-1e-6:
    ea=edges[i]@rot[k,i].T;eb=edges[j]@rot[k,j].T;a=np.cross(ea[:,None,:],eb[None,:,:]).reshape(-1,3);length=np.linalg.norm(a,axis=1);a=a[length>1e-7]/length[length>1e-7,None];a=np.where((((centers[k,i]-centers[k,j])@a.T)>=0)[:,None],a,-a);axes=np.concatenate([axes,a]);gs=gaps(axes);mins=gs.min(0);cross_count+=1
   if mins.max()<-.001:
    subdivide_pair(k,i,j,0,1);continue
   valid=np.flatnonzero(mins>=min(.0001,float(mins.max())-1e-8));flex=np.abs(axes[valid]@Q[:,2]);score=flex+.01*np.minimum(mins[valid],5);index=valid[int(score.argmax())];n=axes[index];minimum_gap=min(minimum_gap,float(mins[index]));margin=min(.0001,float(mins[index])-1e-7);coef=n@Q
   for side,t in enumerate((k,k+1)):
    indices=list(range(t*54+i*3,t*54+i*3+3))+list(range(t*54+j*3,t*54+j*3+3));constraint(indices,list(-coef)+list(coef),gs[side,index]-margin)
 if k%40==0:print('separators',k,'of',K-1,'constraints',len(rhs),flush=True)
for k in range(K):
 for i in range(18):constraint(list(range(k*54+i*3,k*54+i*3+3)),list(-Q[1]),world[k][i][:,1].min()+1e-7)
A=coo_matrix((vv,(rr,cc)),shape=(len(rhs),NV)).tocsr();rhs=np.array(rhs);feasible=np.r_[np.zeros(N),abs(target.ravel()),np.zeros(NS)];violation=float(np.max(A@feasible-rhs));assert violation<1e-6,violation
print('Solving',NV,'variables',len(rhs),'constraints; reference feasible',violation,flush=True);start=time.time();sol=linprog(cost,A_ub=A,b_ub=rhs,bounds=bounds,method='highs',options={'time_limit':600,'dual_feasibility_tolerance':1e-7,'primal_feasibility_tolerance':1e-7});report={'success':bool(sol.success),'message':sol.message,'seconds':time.time()-start,'variables':NV,'constraints':len(rhs),'reference_max_violation':violation,'adaptive_intervals':adaptive_records,'reference_min_common_gap':minimum_gap,'cross_axis_intervals':cross_count,'reference_sha256':hashlib.sha256(refpath.read_bytes()).hexdigest(),'desired_sha256':hashlib.sha256(fitpath.read_bytes()).hexdigest()};print(report,flush=True)
if not sol.success:(O/'failure.json').write_text(json.dumps(report,indent=2)+'\n');raise RuntimeError(sol.message)
offset=sol.x[:N].reshape(K,18,3);report.update(objective=float(sol.fun),reference_objective=float(cost@feasible),max_screen_offset=float(np.linalg.norm(offset[:,:,:2],axis=-1).max()),max_depth_offset=float(abs(offset[:,:,2]).max()),max_constraint_violation=float(np.max(A@sol.x-rhs)))
for k,sample in enumerate(ref['samples']):
 for i,p in enumerate(sample['poses']):p['center']=(centers[k,i]+Q@offset[k,i]).tolist();p['global_source_fit_camera_correction']=offset[k,i].tolist()
ref['status']='PRIVATE_GLOBALLY_SEPARATED_PATH_REQUIRES_CONTINUOUS_AND_SOURCE_AUDITS';ref['limitations'].append('Globally constrained source-plane refit uses reference separating planes. Terrain and continuous rotation bounds require independent audits.');(O/'motion.json').write_text(json.dumps(ref,indent=2)+'\n');(O/'fit.json').write_text(json.dumps(report,indent=2)+'\n')

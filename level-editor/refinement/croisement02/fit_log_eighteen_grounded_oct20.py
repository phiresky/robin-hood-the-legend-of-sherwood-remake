"""Separate all eighteen rigid endpoint solids against exact bank triangles."""
from pathlib import Path
import sys,json,os
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from scipy.spatial import ConvexHull
from scipy.optimize import minimize,LinearConstraint,linprog
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)];from render_slots import acquire,release
from terrain_triangle_clearance import Terrain
O=D/'eighteen-terminal-contacts-oct20-v2';O.mkdir(exist_ok=False);source=json.loads((D/'eighteen-terminal-contacts-oct20-v1/fit.json').read_text());terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);verts=[np.array(p['vertices'])for p in source['poses']];faces=[np.array(p['triangles'])for p in source['poses']];P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]]);H=30*P.T@P+.15*np.eye(3);N=18
normals=[];edges=[]
for v in verts:
 hull=ConvexHull(v);t=v[hull.simplices];e=np.concatenate([t[:,1]-t[:,0],t[:,2]-t[:,1],t[:,0]-t[:,2]]);e/=np.linalg.norm(e,axis=1)[:,None];edges.append(np.unique(np.round(e,7),axis=0));normals.append(np.unique(np.round(hull.equations[:,:3],7),axis=0))
axes={}
for i in range(N):
 for j in range(i):
  c=np.cross(edges[i][:,None,:],edges[j][None,:,:]).reshape(-1,3);length=np.linalg.norm(c,axis=1);c=c[length>1e-8]/length[length>1e-8,None];axes[j,i]=np.unique(np.round(np.concatenate([normals[i],normals[j],c]),7),axis=0)
def separation(j,i,offset):
 a=axes[j,i];x=(verts[j]+offset[j])@a.T;y=(verts[i]+offset[i])@a.T;g=np.maximum(x.min(0)-y.max(0),y.min(0)-x.max(0));k=g.argmax();n=a[k];n=n if ((verts[i].mean(0)+offset[i])-(verts[j].mean(0)+offset[j]))@n>=0 else -n;return float(g[k]),n
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 offset=np.zeros((N,3));history=[]
 for iteration in range(18):
  A=[];lower=[]
  for i in range(N):
   for j in range(i):
    gap,n=separation(j,i,offset);row=np.zeros((N,3));row[i]=n;row[j]=-n;A.append(row.ravel());lower.append(-gap+n@(offset[i]-offset[j])+.001)
  for i,v in enumerate(verts):
   now=v+offset[i];c=terrain.clearance(now,faces[i]);grad=np.array([(terrain.clearance(now+np.eye(3)[k]*.02,faces[i])-c)/.02 for k in range(3)]);row=np.zeros((N,3));row[i]=grad;A.append(row.ravel());lower.append(-c+grad@offset[i]+.001);A.append(-row.ravel());lower.append(c-grad@offset[i]-1.25)
  matrix=np.array(A);minimum=np.array(lower);bounds=[(-70,70)]*(N*3);feasible=linprog(np.zeros(N*3),A_ub=-matrix,b_ub=-minimum,bounds=bounds,method='highs')
  if not feasible.success:raise RuntimeError('No bounded feasible endpoint correction: '+feasible.message)
  def loss(x):
   q=x.reshape(N,3);return float(np.einsum('bi,ij,bj->',q,H,q)+.1*q[:,1].sum())
  def gradient(x):
   g=2*x.reshape(N,3)@H;g[:,1]+=.1;return g.ravel()
  r=minimize(loss,feasible.x,jac=gradient,method='SLSQP',constraints=[LinearConstraint(matrix,minimum,np.inf)],bounds=bounds,options={'maxiter':200,'ftol':1e-8});offset=r.x.reshape(N,3);pairs=[{'pair':[j,i],'gap':separation(j,i,offset)[0]}for i in range(N)for j in range(i)];bank=[terrain.clearance(v+offset[i],faces[i])for i,v in enumerate(verts)];entry={'iteration':iteration,'solver_success':bool(r.success),'minimum_pair':min(p['gap']for p in pairs),'minimum_terrain':min(bank),'maximum_projection_shift':float(np.linalg.norm(offset@P.T,axis=1).max()),'bank_clearances':bank};history.append(entry);print(entry,flush=True)
  poses=[dict(p,center=(np.array(p['center'])+offset[i]).tolist(),vertices=(verts[i]+offset[i]).tolist(),contact_offset=offset[i].tolist())for i,p in enumerate(source['poses'])];(O/'fit.json').write_text(json.dumps({'status':'PRIVATE_18_RIGID_ENDPOINT_CONTACT_FIT_SOURCE_AND_SUPPORT_UNVERIFIED','poses':poses,'history':history,'pairs':pairs,'limitations':['Every approved solid retained rigidly.','Positive clearance alone does not prove support: floating bodies must be grounded through terrain or body contacts.','Source comparison and intermediate trajectory still required.']},indent=2)+'\n')
  if entry['minimum_pair']>=-1e-5 and entry['minimum_terrain']>=-.001 and max(bank)<=1.251:break
finally:release()

"""Plan all rigid-body translations together so clearance corrections anticipate obstacles."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.optimize import linprog
from scipy.spatial import ConvexHull
from scipy.sparse import coo_matrix
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');I=D/'eighteen-native-banklift-dense-oct20-v2';O=D/'eighteen-native-global-oct20-v3';O.mkdir(exist_ok=False);m=json.loads((I/'motion.json').read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());local=[np.array(v)-np.mean(v,axis=0)for v in src['custom_vertices']];hulls=[ConvexHull(v)for v in local];S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));basis=np.array([[1,0,0],[0,-C,S],[0,S,C]]);N=len(m['samples']);ticks=np.array([s['tick']for s in m['samples']]);centers=np.array([[p['center']for p in s['poses']]for s in m['samples']]);rots=np.array([[p['rotation']for p in s['poses']]for s in m['samples']]);verts=[[v@r.T+c for v,r,c in zip(local,rr,cc)]for rr,cc in zip(rots,centers)];normals=[[h.equations[:,:3]@r.T for h,r in zip(hulls,rr)]for rr in rots];offset=np.zeros((N,18,3));pair={};bank={};size=N*54
sys.path[:0]=[str(Path.cwd()/'level-editor/refinement'),str(D.parent/'physical-trap-motion-oct13-v1')]
from terrain_triangle_clearance import Terrain
from render_slots import acquire,release
terrain=Terrain(json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/bank-contact-all-triangles.json').read_text())['triangles'])
def gap_bank(v,i):
 uv=v[:,[0,2]];ids=np.flatnonzero(np.all(terrain.hi>=uv.min(0)-1e-9,axis=1)&np.all(terrain.lo<=uv.max(0)+1e-9,axis=1));height=max(0,float(terrain.t[ids,:,1].max()))if len(ids)else 0.;lower=float(v[:,1].min()-height)
 return lower if lower>=-.00001 else float(terrain.clearance(v,hulls[i].simplices))
def intersection(t,i,j,x,y):
 ni=normals[t][i];nj=normals[t][j];di=hulls[i].equations[:,3]-ni@x.mean(0);dj=hulls[j].equations[:,3]-nj@y.mean(0)
 # Hull centroid is the mean of original vertices, not triangulated face points.
 di=hulls[i].equations[:,3]-ni@(centers[t,i]+offset[t,i]);dj=hulls[j].equations[:,3]-nj@(centers[t,j]+offset[t,j]);a=np.concatenate([ni,nj]);d=np.r_[di,dj];anchor=(centers[t,i]+offset[t,i]+centers[t,j]+offset[t,j])/2
 q=linprog([0,0,0,-1],A_ub=np.c_[a,np.ones(len(a))],b_ub=-d-a@anchor,bounds=[(None,None)]*4,method='highs');assert q.success,q.message;return q.x[3]
def solve():
 rows=[];cols=[];vals=[];rhs=[]
 def add(items,b):
  row=len(rhs)
  for idx,v in items:
   if abs(v)>1e-12:rows.append(row);cols.append(idx);vals.append(v)
  rhs.append(b)
 def terms(t,i,vec):return [(t*54+i*3+k,float(v))for k,v in enumerate(vec@basis.T)]
 bounds=[]
 for t,tick in enumerate(ticks):
  limit=160*np.sin(np.pi*tick/87)
  for i in range(18):
   for k in range(3):bounds.append((-limit,limit))
   add(terms(t,i,np.array([0,-1,0])),float(verts[t][i][:,1].min()))
   if t:
    dt=ticks[t]-ticks[t-1]
    for k in range(3):
     axis=np.eye(3)[k];delta=centers[t,i,k]-centers[t-1,i,k]
     add(terms(t,i,axis)+terms(t-1,i,-axis),32*dt-delta)
     add(terms(t,i,-axis)+terms(t-1,i,axis),32*dt+delta)
 for (t,i),(axis,b)in bank.items():add(terms(t,i,-axis),-b)
 for (t,j,i),(axis,b)in pair.items():add(terms(t,i,-axis)+terms(t,j,axis),-b)
 for k in range(size):add([(k,1),(size+k,-1)],0);add([(k,-1),(size+k,-1)],0)
 bounds.extend([(0,None)]*size);cost=np.r_[np.zeros(size),np.tile([50,50,1],N*18)];A=coo_matrix((vals,(rows,cols)),shape=(len(rhs),2*size)).tocsr();result=linprog(cost,A_ub=A,b_ub=rhs,bounds=bounds,method='highs');assert result.success,result.message
 return result.x[:size].reshape(N,18,3)@basis
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 cache=json.loads((D/'eighteen-native-global-oct20-v2/constraints-00.json').read_text())
 for (t,j,i),oldaxis,oldminimum in cache['pair']:
  axis=centers[t,i]-centers[t,j];axis=axis/np.linalg.norm(axis);basegap=float((verts[t][i]@axis).min()-(verts[t][j]@axis).max());pair[t,j,i]=(axis,.025*np.sin(np.pi*ticks[t]/87)-basegap)
 offset=solve();np.savez_compressed(O/'offset-checkpoint.npz',offset=offset);print('Seed globally planned',flush=True)
 for iteration in range(40):
  hits=0;bankhits=0;worst=0.
  for t,tick in enumerate(ticks):
   margin=.025*np.sin(np.pi*tick/87)
   for i,v in enumerate(verts[t]):
    gap=gap_bank(v+offset[t,i],i)
    if gap<-.0001:
     key=t,i;minimum=offset[t,i,1]-gap+.001;bank[key]=(np.array([0,1,0]),max(minimum,bank.get(key,(None,-np.inf))[1]));bankhits+=1
    x=v+offset[t,i]
    for j in range(i):
     y=verts[t][j]+offset[t,j]
     if np.any(x.max(0)<y.min(0)-margin)or np.any(y.max(0)<x.min(0)-margin):continue
     axes=np.concatenate([normals[t][i],normals[t][j],np.eye(3),[basis[2]]]);direction=(x.mean(0)-y.mean(0))@axes.T;axes=np.where((direction>=0)[:,None],axes,-axes);gaps=(x@axes.T).min(0)-(y@axes.T).max(0)
     if gaps.max()>=margin-1e-5:continue
     radius=intersection(t,i,j,x,y)
     if radius<=(-margin/2 if margin>.0001 else .00001):continue
     axis=centers[t,i]-centers[t,j];axis=axis/np.linalg.norm(axis);basegap=float((verts[t][i]@axis).min()-(verts[t][j]@axis).max());pair[t,j,i]=(axis,margin-basegap);hits+=1;worst=max(worst,float(radius))
  print({'iteration':iteration,'pair_hits':hits,'bank_hits':bankhits,'worst_radius':worst,'constraints':len(pair)+len(bank)},flush=True)
  if not hits and not bankhits:break
  (O/f'constraints-{iteration:02d}.json').write_text(json.dumps({'pair':[[list(k),a.tolist(),b]for k,(a,b)in pair.items()],'bank':[[list(k),a.tolist(),b]for k,(a,b)in bank.items()]}));offset=solve();np.savez_compressed(O/'offset-checkpoint.npz',offset=offset);print({'max_screen_shift':float(np.linalg.norm(offset@basis[:2].T,axis=2).max()),'max_world_shift':float(np.linalg.norm(offset,axis=2).max())},flush=True)
 else:raise RuntimeError('Iteration bound')
 for t,sample in enumerate(m['samples']):
  for i,p in enumerate(sample['poses']):p['center']=(centers[t,i]+offset[t,i]).tolist();p['global_collision_correction']=offset[t,i].tolist()
 m['status']='PRIVATE_GLOBAL_MOTION_REQUIRES_INDEPENDENT_AUDITS';m['global_input_sha256']=hashlib.sha256((I/'motion.json').read_bytes()).hexdigest();m['limitations'].append('Translations are inferred with a global source-weighted clearance fit; no physical simulation fidelity claimed.');(O/'motion.json').write_text(json.dumps(m,indent=2)+'\n')
finally:release()

"""Fair a retained branch band's inferred ray depth; all native projections fixed."""
import json,hashlib
from pathlib import Path
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import csr_matrix
from continuous_wood_field import RAY,SIN,COS
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'level-editor/work/croisement02-refinement/wood-sweep-cpu-review'
def main():
 source=BASE/'retained-step32-v3/band.npz';output=BASE/'retained-step32-fair-v1'
 if output.exists():raise FileExistsError(output)
 m=np.load(source);v=m['vertices'];f=m['faces'];t=v[f];n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);normal2=np.sum(n*n,1);vn=np.zeros_like(v)
 for j in range(3):np.add.at(vn,f[:,j],n)
 vn/=np.maximum(np.linalg.norm(vn,axis=1)[:,None],1e-12)
 dist,near=cKDTree(v).query(v,k=64);weight=np.exp(-dist**2/(2*1.5**2))*np.maximum(0,np.einsum('ij,ikj->ik',vn,vn[near]))**8
 weight/=weight.sum(1)[:,None];K=csr_matrix((weight.ravel(),(np.repeat(np.arange(len(v)),64),near.ravel())),shape=(len(v),len(v)))
 z=v[:,2];w=np.clip((z-135)/5,0,1)*np.clip((165-z)/5,0,1);w=w*w*(3-2*w)
 original=v@RAY;d=np.zeros(len(v));history=[]
 for iteration in range(80):
  direction=K@(original+d)-(original+d);direction=K@direction;direction*=w
  scale=.8
  for attempt in range(20):
   candidate=np.clip(d+scale*direction,-3,3);new=v+candidate[:,None]*RAY;q=new.astype(np.float32)[f];nn=np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]);frac=np.sum(n*nn,1)/normal2
   if frac.min()>.1 and np.linalg.norm(nn,axis=1).min()/2>1e-9:break
   scale*=.5
  else:break
  delta=float(np.max(abs(candidate-d)));d=candidate;history.append(dict(iteration=iteration,step=scale,delta=delta))
  if delta<1e-5:break
 output.mkdir();np.savez_compressed(output/'band.npz',vertices=new,faces=f,original_vertex_ids=m['original_vertex_ids'])
 drift=np.max(abs((-new[:,1]*SIN-new[:,2]*COS)-(-v[:,1]*SIN-v[:,2]*COS)))
 report=dict(status='CPU ANATOMY STUDY ONLY',source=str(source),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),maximum_displacement=float(abs(d).max()),maximum_source_projection_drift=float(drift),minimum_triangle_normal_fraction=float(frac.min()),iterations=history,fixed_boundary_vertices=bool(np.array_equal(new[(z<=135)|(z>=165)],v[(z<=135)|(z>=165)])))
 (output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items() if k!='iterations'})
if __name__=='__main__':main()

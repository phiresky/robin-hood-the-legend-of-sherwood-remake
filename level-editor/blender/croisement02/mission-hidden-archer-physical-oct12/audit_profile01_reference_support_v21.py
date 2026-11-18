"""Check retained support-axis penetration of the eight closed lobe envelopes."""
from pathlib import Path
import json
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'reference-alpha-lobes-v21'
d=np.load(OUT/'art-depth-mesh.npz');v=d['vertices'];f=d['triangles'];a=f.ravel();bb=f[:,[1,2,0]].ravel();n,labels=connected_components(coo_matrix((np.ones(len(a)),(a,bb)),shape=(len(v),len(v))),directed=False)
assert n==32
spec=json.loads((B/'eight-clusters-v11/initial-spec.json').read_text());controls=[r for r in spec['controls'] if r['kind']!='ellipsoid'];points=np.concatenate([np.linspace(r['start'],r['end'],201) for r in controls]);rows=[]
for k in range(8):
 assert (labels==3*k).sum()==162
 tri=v[f[np.all(labels[f]==3*k,axis=1)]];u=tri[:,1,:2]-tri[:,0,:2];w=tri[:,2,:2]-tri[:,0,:2];det=u[:,0]*w[:,1]-u[:,1]*w[:,0];valid=np.abs(det)>1e-10;tri=tri[valid];u=u[valid];w=w[valid];det=det[valid]
 p=points[:,None,:2]-tri[None,:,0,:2];a=(p[:,:,0]*w[:,1]-p[:,:,1]*w[:,0])/det;c=(u[:,0]*p[:,:,1]-u[:,1]*p[:,:,0])/det;inside=(a>=-1e-8)&(c>=-1e-8)&(a+c<=1+1e-8)
 dep=tri[None,:,0,2]+a*(tri[None,:,1,2]-tri[None,:,0,2])+c*(tri[None,:,2,2]-tri[None,:,0,2]);low=np.min(np.where(inside,dep,np.inf),axis=1);high=np.max(np.where(inside,dep,-np.inf),axis=1);within=(points[:,2]>=low)&(points[:,2]<=high);ids=np.where(within)[0];rows.append(dict(lobe=k,support_axis_samples_inside=int(within.sum()),first_witness=points[ids[0]].tolist() if len(ids) else None))
r=dict(scope='Geometric closed-lobe envelope only; alpha-aware visible support and actual tree attachment still require views.',samples_per_support_segment=201,rows=rows,all_eight_axis_intersect=all(r['support_axis_samples_inside']>0 for r in rows));(OUT/'support-envelope-intersection.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))

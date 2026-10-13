"""Inspect a coplanar edge flip without changing saved geometry."""
from pathlib import Path
import json,numpy as np
from build_retained_receiver_leaf_proof import load,arr
from qualify import matrix
b=Path(__file__).resolve().parents[4]/'level-editor/work/active/croisement02/connected-sprig-candidate-v11';rows=[];r=np.deg2rad(35)
for frame in range(14):
 d,raw=load(b/f'combined-source-context-v1/frame-{frame:02}.glb');node=d['nodes'][0];p=d['meshes'][node['mesh']]['primitives'][1];v=arr(d,raw,p['attributes']['POSITION']).astype(float);sa=d['animations'][0]['samplers'][0];w=arr(d,raw,sa['output']).reshape(15,-1)[frame]
 for target,weight in zip(p.get('targets',[]),w):v+=arr(d,raw,target['POSITION'])*weight
 W=matrix(node);v=(np.c_[v,np.ones(len(v))]@W.T)[:,:3];q=np.c_[v[:,0],v[:,2]*np.sin(r)-v[:,1]*np.cos(r),v[:,1]*np.sin(r)+v[:,2]*np.cos(r)];old=np.array([[16467,17011,17010],[16467,16459,17011]]);new=np.array([[17010,16467,16459],[17010,16459,17011]])
 def area(pts):
  u=pts[:,1]-pts[:,0];v=pts[:,2]-pts[:,0];return (u[:,0]*v[:,1]-u[:,1]*v[:,0]).tolist()
 t=v[old[0]];n=np.cross(t[1]-t[0],t[2]-t[0]);n/=np.linalg.norm(n);dist=float(np.dot(v[16459]-t[0],n));rows.append(dict(frame=frame,coplanarity_error=dist,old_area=area(q[old,:2]),new_area=area(q[new,:2]),old_quantized_area=area(np.round(q[old,:2]*16)/16),new_quantized_area=area(np.round(q[new,:2]*16)/16)))
(b/'gpu-v4-coplanar-edge-flip-proposal.json').write_text(json.dumps(dict(status='PRIVATE_PROPOSAL_NO_MODEL_CHANGED',rows=rows),indent=2)+'\n');print(json.dumps(rows,indent=2))

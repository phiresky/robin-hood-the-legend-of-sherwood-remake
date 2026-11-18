"""Repair one boolean boundary vertex on the saved float32 lattice, then audit anew."""
import hashlib,itertools,json
import numpy as np
from cart_motion_glb_survey import OUT
from cart_panel_receiver_surface_contact import crossings

def main():
 source=OUT/'south-cart/canopy-structural-cut-v3';dest=OUT/'south-cart/canopy-structural-cut-v4';m=json.loads((source/'construction.json').read_text());mesh=np.load(source/'canopy-mesh.npz');arrays={k:mesh[k].copy()for k in mesh.files};positions=arrays['positions'].astype('f4');v,inv=np.unique(positions.astype(float),axis=0,return_inverse=True);f=inv.reshape(-1,3);target=np.array([1057.29345703125,60.284324645996094,1660.970947265625]);index=np.flatnonzero((v==target).all(1));assert len(index)==1;index=int(index[0]);tri=v[f];near=(tri.max(1)>=target-4).all(1)&(tri.min(1)<=target+4).all(1);faces=f[near];steps=[]
 for axis in range(3):
  values={0:np.float32(target[axis])}
  for direction in [-1,1]:
   q=np.float32(target[axis])
   for step in [1,2]:q=np.nextafter(q,np.float32(np.inf*direction));values[step*direction]=q
  steps.append(values)
 candidates=[]
 for delta in itertools.product(range(-2,3),repeat=3):
  q=np.array([steps[i][d]for i,d in enumerate(delta)],float);candidates.append((float(np.linalg.norm(q-target)),delta,q))
 tested=[];chosen=None
 for distance,delta,q in sorted(candidates,key=lambda x:x[0]):
  test=v.copy();test[index]=q;count=crossings(test,faces,test,faces)['strict_edge_triangle_crossings'];tested.append(dict(steps=delta,distance=distance,crossings=count))
  if count==0:chosen=q;break
 assert chosen is not None,tested;mask=(positions==target).all(1);arrays['positions'][mask]=chosen;assert mask.any();dest.mkdir(exist_ok=False);np.savez_compressed(dest/'canopy-mesh.npz',**arrays);m['parent_mesh_sha256']=m['mesh_sha256'];m['mesh_sha256']=hashlib.sha256((dest/'canopy-mesh.npz').read_bytes()).hexdigest();m['parent_editable_sha256']=m.pop('editable_sha256');m['rounding_repair']=dict(vertex_before=target.tolist(),vertex_after=chosen.tolist(),distance=float(np.linalg.norm(chosen-target)),duplicated_vertices=int(mask.sum()),local_faces=len(faces),tested_candidates=tested,limits=['Private float32 boundary repair, not a full-surface acceptance. Full audits and new saved-model review required.','UVs and topology are unchanged.']);(dest/'construction.json').write_text(json.dumps(m,indent=2)+'\n');print(m['rounding_repair'],flush=True)
if __name__=='__main__':main()

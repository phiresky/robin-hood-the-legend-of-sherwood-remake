"""Locate the rejected recess's self-crossings without treating tiny hits as harmless."""
import json
import numpy as np
from cart_motion_glb_survey import OUT,load

def main():
 dest=OUT/'south-cart/canopy-recess-candidate-v7';m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old=next((v,f)for n,v,f in load(scope['family']['physical']['applied'][0])if n=='Tipped barrel canopy shell');v,f=next((v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))if n=='Tipped barrel canopy shell');old=(np.load(dest/'prewarp-vertices.npy'),f);tri=v[f];examples=np.array(json.loads((dest/'self-contact-audit.json').read_text())['rows'][1]['example_points']);lo=examples.min(0)-1;hi=examples.max(0)+1;indices=np.flatnonzero((tri.max(1)>=lo).all(1)&(tri.min(1)<=hi).all(1));subset=f[indices];edges=np.unique(np.sort(np.concatenate([subset[:,[0,1]],subset[:,[1,2]],subset[:,[2,0]]]),axis=1),axis=0);t=tri[indices];rows=[]
 for i,j in edges:
  start=v[i];direction=v[j]-start;e1=t[:,1]-t[:,0];e2=t[:,2]-t[:,0];h=np.cross(np.broadcast_to(direction,e2.shape),e2);det=np.einsum('ij,ij->i',e1,h);valid=np.abs(det)>1e-9;inv=np.divide(1,det,out=np.zeros_like(det),where=valid);s=start-t[:,0];u=inv*np.einsum('ij,ij->i',s,h);q=np.cross(s,e1);b=inv*(q@direction);fraction=inv*np.einsum('ij,ij->i',e2,q);hit=valid&(u>1e-6)&(b>1e-6)&(u+b<1-1e-6)&(fraction>1e-5)&(fraction<1-1e-5)
  for k in np.flatnonzero(hit):
   face=f[indices[k]];rows.append(dict(edge=[int(i),int(j)],face=int(indices[k]),edge_original=old[0][[i,j]].tolist(),triangle_original=old[0][face].tolist(),edge_new=v[[i,j]].tolist(),triangle_new=v[face].tolist(),fraction=float(fraction[k]),barycentric=[float(1-u[k]-b[k]),float(u[k]),float(b[k])],nearest_original_vertex_gap=float(np.linalg.norm(old[0][[i,j],None,:]-old[0][face][None,:,:],axis=2).min())))
 report=dict(candidate_sha256=m['model_sha256'],region=[lo.tolist(),hi.tolist()],tested_faces=len(indices),crossings=len(rows),rows=rows);(dest/'crossing-diagnosis.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='rows'}));print(json.dumps(rows[:2],indent=2))
if __name__=='__main__':main()

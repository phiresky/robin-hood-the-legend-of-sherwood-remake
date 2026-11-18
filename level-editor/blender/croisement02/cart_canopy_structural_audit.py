"""Validate saved structural cut topology and complete strict self-intersections."""
import argparse,json
import numpy as np
from cart_motion_glb_survey import OUT,load
from cart_panel_receiver_surface_contact import crossings

def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',default='canopy-structural-cut-v1');args=p.parse_args();dest=OUT/'south-cart'/args.folder;m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];rows=[]
 for label,binding in [('baseline',scope['family']['physical']['applied'][0]),('candidate',dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))]:
  v,f=next((v,f) for n,v,f in load(binding) if n=='Tipped barrel canopy shell');v,inv=np.unique(v,axis=0,return_inverse=True);f=inv[f];edges=np.sort(np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]),axis=1);edges,counts=np.unique(edges,axis=0,return_counts=True);tri=v[f];volume=np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])).sum()/6
  row=dict(model=label,vertices=len(v),faces=len(f),edges=len(edges),nonmanifold_edges=int((counts!=2).sum()),volume=float(volume),minimum_y=float(v[:,1].min()),self_crossings=crossings(v,f,v,f));rows.append(row);print(json.dumps(row),flush=True)
  (dest/'structural-audit.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],rows=rows,limits=['Strict crossing test excludes coplanar/tangent contact.','Closed topology is checked after exact position welding in saved float32 geometry.']),indent=2)+'\n')
if __name__=='__main__':main()

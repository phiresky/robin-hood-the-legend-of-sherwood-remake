"""Check unchanged canopy edges against all changed triangles, the reciprocal half."""
import json
import numpy as np
from cart_motion_glb_survey import OUT,load
from cart_panel_receiver_surface_contact import crossings

def main():
 dest=OUT/'south-cart/canopy-recess-candidate-v7';m=json.loads((dest/'manifest.json').read_text());v,f=next((v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))if n=='Tipped barrel canopy shell');pre=np.load(dest/'prewarp-vertices.npy');changed=np.any((np.linalg.norm(v-pre,axis=1)>1e-6)[f],axis=1);target=f[changed];unchanged=f[~changed];lo=np.minimum(pre[target],v[target]).min((0,1));hi=np.maximum(pre[target],v[target]).max((0,1));tri=v[unchanged];overlap=(tri.max(1)>=lo).all(1)&(tri.min(1)<=hi).all(1);source=unchanged[overlap];print('Reciprocal source/target faces',len(source),len(target),flush=True);rows=[]
 for label,points in [('baseline',pre),('candidate',v)]:
  result=crossings(points,source,points,target);rows.append(dict(model=label,**result));print(label,result['strict_edge_triangle_crossings'],flush=True)
 (dest/'self-contact-reciprocal.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],unchanged_faces=len(unchanged),aabb_overlap_unchanged_faces=len(source),changed_faces=len(target),rows=rows,limits=['Completes the edge-direction coverage of self-contact-audit.json.','Strict intersection excludes coplanar contact; no whole-model claim without saved-view review.']),indent=2)+'\n')
if __name__=='__main__':main()

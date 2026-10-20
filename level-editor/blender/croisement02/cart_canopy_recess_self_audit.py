"""Compare strict canopy self-crossings on changed faces with the retained baseline."""
import json
import numpy as np
from cart_motion_glb_survey import OUT,load
from cart_panel_receiver_surface_contact import crossings

def main():
 dest=OUT/'south-cart/canopy-recess-candidate-v7';m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old=next((v,f)for n,v,f in load(scope['family']['physical']['applied'][0])if n=='Tipped barrel canopy shell');new=next((v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))if n=='Tipped barrel canopy shell');old=(np.load(dest/'prewarp-vertices.npy'),new[1]);changed=np.linalg.norm(new[0]-old[0],axis=1)>1e-6;selected=np.any(changed[new[1]],axis=1);faces=new[1][selected];rows=[]
 for label,(v,f)in [('baseline',old),('candidate',new)]:
  result=crossings(v,faces,v,f);rows.append(dict(model=label,**result));print(label,result['strict_edge_triangle_crossings'],flush=True)
 (dest/'self-contact-audit.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],changed_faces=int(selected.sum()),rows=rows,limits=['Strict noncoplanar edge crossings only.','Tests changed-face edges against the entire canopy. Reciprocal unchanged edges versus changed faces still require confirmation if this test finds any issue.']),indent=2)+'\n')
if __name__=='__main__':main()

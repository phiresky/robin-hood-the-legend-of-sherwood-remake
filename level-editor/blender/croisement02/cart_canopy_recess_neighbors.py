"""Check all unchanged endpoint neighbors that overlap the changed canopy region."""
import argparse,json
import numpy as np
from cart_motion_glb_survey import OUT,load
from cart_panel_receiver_surface_contact import crossings

def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',default='canopy-recess-candidate-v7');p.add_argument('--full',action='store_true');args=p.parse_args();dest=OUT/'south-cart'/args.folder;m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};new={n:(v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))};v,f=new['Tipped barrel canopy shell'];
 if args.full:lo=v.min(0);hi=v.max(0)
 else:
  pre=np.load(dest/'prewarp-vertices.npy');changed=np.linalg.norm(v-pre,axis=1)>1e-4;lo=np.minimum(v[changed],pre[changed]).min(0);hi=np.maximum(v[changed],pre[changed]).max(0)
 excluded={'Tipped barrel canopy shell','Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1'};rows=[];separated=[]
 for name,(other,of)in new.items():
  if name in excluded:continue
  if not((other.max(0)>=lo).all()and(other.min(0)<=hi).all()):separated.append(name);continue
  for label,canopy in [('baseline',old['Tipped barrel canopy shell']),('candidate',(v,f))]:
   cv,cf=canopy;row=dict(part=name,model=label,canopy_edges=crossings(cv,cf,other,of),neighbor_edges=crossings(other,of,cv,cf));rows.append(row);print(name,label,row['canopy_edges']['strict_edge_triangle_crossings'],row['neighbor_edges']['strict_edge_triangle_crossings'],flush=True)
 (dest/'neighbor-contact-audit.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],changed_bounds=[lo.tolist(),hi.tolist()],unchanged_separated_neighbors=separated,rows=rows,limits=['Preserved carpentry intersections can be intentional; compare locations and source structure before accepting or rejecting.','Strict crossings exclude coplanar/tangent contact and containment.']),indent=2)+'\n')
if __name__=='__main__':main()

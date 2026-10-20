"""Inspect frozen roof/post contact locations without inventing a joint mechanism."""
import argparse,json,sys
import numpy as np
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
from cart_panel_receiver_surface_contact import crossings
from cart_panel_support_contacts import surface_distance

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args();root=OUT/'south-cart';src=root/'canopy-structural-cut-v4';m=json.loads((src/'manifest.json').read_text());objects=load(dict(model=str((src/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));roof,rf=next((v,f)for n,v,f in objects if n=='Tipped barrel canopy shell');dest=root/'roof-chassis-contact-survey-v2';dest.mkdir(exist_ok=False)
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release;acquire(directory=a.pool)
 try:
  rows=[]
  for name,v,f in objects:
   if not name.startswith('Canopy post'):continue
   original_vertices=v;v=np.unique(v,axis=0);center=v.mean(0);_,_,axes=np.linalg.svd(v-center,full_matrices=False);axis=axes[0];projection=(v-center)@axis;caps=[]
   for endpoint in [projection.min(),projection.max()]:
    ids=np.abs(projection-endpoint)<.005;points=v[ids];point=points.mean(0);caps.append(dict(world=point.tolist(),map=(point@BASIS.T)[:2].tolist(),post_surface_gap=surface_distance(point,original_vertices,f),roof_surface_gap=surface_distance(point,roof,rf),sampled_cap_vertices=len(points),cap_bounds=[points.min(0).tolist(),points.max(0).tolist()]))
   contact=crossings(original_vertices,f,roof,rf);rows.append(dict(part=name,caps=caps,roof_crossings=contact));print(name,contact["strict_edge_triangle_crossings"],flush=True)
  report=dict(model_sha256=m['model_sha256'],rows=rows,limits=['Principal-axis endpoint cap centers of frozen posts are diagnostic only; near-surface distance is not physical joint evidence.','No proposed partition or changed model. Distances are to actual roof triangles, not camera rays.','Endpoint caps may be inferred original construction; source visibility and contact patches require separate qualification.']);(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(rows))
 finally:release()
if __name__=='__main__':main()

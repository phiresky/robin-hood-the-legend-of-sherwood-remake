"""Independently reopen a private canopy recess and check protected surfaces."""
import argparse,json
import numpy as np
import cart_panel_source_occlusion as source
from cart_panel_receiver_surface_contact import crossings
from cart_motion_glb_survey import OUT,load


def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',default='canopy-recess-candidate-v7');args=p.parse_args();root=OUT/'south-cart';dest=root/args.folder;manifest=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};binding=dict(model=str((dest/'candidate.glb').resolve()),model_sha256=manifest['model_sha256'],position=manifest['position']);new={n:(v,f)for n,v,f in load(binding)};assert old.keys()==new.keys();protected=[]
 for name in old:
  if name=='Tipped barrel canopy shell':continue
  assert np.array_equal(old[name][0],new[name][0]) and np.array_equal(old[name][1],new[name][1]),name;protected.append(name)
 canopy,cf=new['Tipped barrel canopy shell'];source.SCALE=3;depth=source.raster(canopy,cf);rows=[]
 for name in ['Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1']:
  panel,pf=new[name];pd=source.raster(panel,pf);both=np.isfinite(depth)&np.isfinite(pd);delta=np.zeros_like(depth);np.subtract(depth,pd,out=delta,where=both);hidden=both&(delta>.001);row=dict(part=name,panel_edges=crossings(panel,pf,canopy,cf),canopy_edges=crossings(canopy,cf,panel,pf),source_hidden_samples=int(hidden.sum()),source_pixel_area=float(hidden.sum()/source.SCALE**2),maximum_front_depth=float(delta[hidden].max())if hidden.any()else 0);rows.append(row);print(name,row['panel_edges']['strict_edge_triangle_crossings'],row['canopy_edges']['strict_edge_triangle_crossings'],row['source_hidden_samples'],flush=True)
 report=dict(model_sha256=manifest['model_sha256'],protected_parts=protected,canopy_topology_unchanged=False,minimum_y=float(canopy[:,1].min()),sample_grid_step=1/source.SCALE,rows=rows,pass_selected_pairs=all(r['panel_edges']['strict_edge_triangle_crossings']==r['canopy_edges']['strict_edge_triangle_crossings']==r['source_hidden_samples']==0 for r in rows),limits=['Strict edge crossing excludes tangency, coplanarity and complete containment.','Other canopy/body pairs and self-intersection remain unchecked.','No native RGB claim; textures on newly exposed panel regions require saved-model review.'])
 (dest/'independent-contact-audit.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()

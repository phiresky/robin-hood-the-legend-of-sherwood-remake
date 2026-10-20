"""Compare unchanged plank/post edge identities across the canopy correction."""
import argparse,json
from cart_motion_glb_survey import OUT,load
from cart_panel_receiver_surface_contact import crossings

def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',default='canopy-recess-candidate-v7');args=p.parse_args();dest=OUT/'south-cart'/args.folder;m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];old={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};new={n:(v,f)for n,v,f in load(dict(model=str((dest/'candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']))};rows=[]
 for name in ['Broken panel support joint 3','Canopy post -11.890252519299072 1','Split outer board']:
  v,f=old[name];before=crossings(v,f,*old['Tipped barrel canopy shell'],with_edge_evidence=True);after=crossings(v,f,*new['Tipped barrel canopy shell'],with_edge_evidence=True);before_ids={tuple(r['edge'])for r in before['intersecting_edges']};after_ids={tuple(r['edge'])for r in after['intersecting_edges']};row=dict(part=name,baseline=before,candidate=after,new_intersecting_edges=[list(x)for x in sorted(after_ids-before_ids)],no_longer_intersecting_edges=[list(x)for x in sorted(before_ids-after_ids)]);rows.append(row);print(name,'new',len(row['new_intersecting_edges']),'removed',len(row['no_longer_intersecting_edges']),flush=True)
 (dest/'joint-edge-scope.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],rows=rows,limits=['Stable unchanged-neighbor edge identities avoid comparing raw counts from different canopy tessellations.','This does not authorize existing joins or prove all hidden construction is correct; saved views remain necessary.']),indent=2)+'\n')
if __name__=='__main__':main()

"""Preflight the proposed axle supports and unchanged source projection."""
import json,numpy as np
from cart_motion_glb_survey import load,OUT,SIN,COS

def main():
    folder=OUT/'south-cart/coherent-running-gear-v4';p=json.loads((folder/'proposal.json').read_text());assert len(p['bearing_moves'])==4
    scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];mesh={n:v for n,v,_ in load(scope['family']['physical']['initial'][0])};a=np.array(p['initial_centers']);length=a[2]-a[0];length/=np.linalg.norm(length);side=np.cross(length,[0,1,0]);basis=np.array([length,side,[0,1,0]]).T;shift=np.array(p['cabin_view_ray_translation']);bed=(mesh['Continuous bed']+shift)@basis;centers=np.array(p['proposed_centers']);rows=[]
    for move in p['bearing_moves']:
        vertices=(mesh[move['node']]+move['translation'])@basis;overlap=np.minimum(vertices.max(0),bed.max(0))-np.maximum(vertices.min(0),bed.min(0));axle=int(move['node'].split()[2]);center=(centers[axle*2]+centers[axle*2+1])/2@basis;line_contact=vertices[:,0].min()<center[0]<vertices[:,0].max()and vertices[:,2].min()<center[2]<vertices[:,2].max();rows.append(dict(node=move['node'],bed_overlap_extents=overlap.tolist(),bed_contact=bool((overlap>0).all()),axle_line_inside_bearing=bool(line_contact)))
    error=abs(shift[2]*SIN-shift[1]*COS);assert error<1e-10 and all(r['bed_contact']and r['axle_line_inside_bearing']for r in rows)
    report=dict(status='PASS four support contacts and source projection precheck',rows=rows,source_projection_displacement=[float(shift[0]),float(shift[2]*SIN-shift[1]*COS)],minimum_running_gear_height=p['minimum_running_gear_height'],limits=['Aligned box intersections and axle-line crossing; actual underside render remains required.','No artwork preservation claim for newly visible inferred running gear.'])
    (folder/'bearing-contact-precheck.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
if __name__=='__main__':main()

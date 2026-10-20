"""Test articulated panel surfaces against the unchanged canopy before saving motion."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_receiver_surface_contact import crossings


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--axis',required=True);args=parser.parse_args();root=OUT/'south-cart';folder=root/f'joint-landmark-fit-{args.axis}-v1';p=folder/'report.json';fit=json.loads(p.read_text());assert fit['complete_75_to_87'];cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());assert cm['model_sha256']==fit['source_model_sha256'];objects={n:(v,f)for n,v,f in load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))};hinge=np.array(fit['hinge_world']);axis=np.array(fit['hinge_axis']);angles=[0.,min(r['panel_hinge_angle_radians']for r in fit['rows']),max(r['panel_hinge_angle_radians']for r in fit['rows'])];roof,rf=objects['Tipped barrel canopy shell'];rows=[]
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool)
    for angle in angles:
        rot=Rotation.from_rotvec(axis*angle)
        for name in ['Broken cabin panel','Physical window frame']:
            v,f=objects[name];v=rot.apply(v-hinge[0])+hinge[0];a=crossings(v,f,roof,rf);b=crossings(roof,rf,v,f);row=dict(panel_part=name,hinge_degrees=float(np.rad2deg(angle)),panel_edges_into_canopy=a,canopy_edges_into_panel=b);rows.append(row);print(name,float(np.rad2deg(angle)),a['strict_edge_triangle_crossings'],b['strict_edge_triangle_crossings'],flush=True)
    (folder/'surface-contact-audit.json').write_text(json.dumps(dict(source_model_sha256=cm['model_sha256'],pose_fit_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),rows=rows,limits=['Selected extrema and terminal pose only; no continuous swept collision certificate.','Strict edge-triangle crossings exclude coplanar/edge contact and do not by themselves cover containment.','Root rigid pose is irrelevant to relative panel/canopy crossings, so only hinge rotation is applied.','Other support joints and detached boards are not qualified by this check.']),indent=2)+'\n')

if __name__=='__main__':main()

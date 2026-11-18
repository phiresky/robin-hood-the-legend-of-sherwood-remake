"""Check the inferred wheel path against the pinned viewport ground surface."""
import argparse,hashlib,json
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import load,OUT

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--ground-contact',action='store_true');args=parser.parse_args()
    terrain=OUT/'terrain-context-v1';pins=json.loads((terrain/'manifest.json').read_text())
    for name,digest in pins['pins'].items():assert hashlib.sha256((terrain/name).read_bytes()).hexdigest()==digest
    geometry=load(dict(model=str(terrain/'model.glb'),model_sha256=pins['pins']['model.glb'],position=[0,0,0]))
    # The viewport places the ground under its Z-up map frame, rotated -90 degrees about X.
    conversion=np.array([[1,0,0],[0,0,1],[0,-1,0]])
    triangles=np.concatenate([(v@conversion.T)[f]for _,v,f in geometry]);xz=triangles[:,:,[0,2]]
    def ground_height(x,z):
        a=xz[:,0];b=xz[:,1]-a;c=xz[:,2]-a;q=np.array([x,z])-a;det=b[:,0]*c[:,1]-b[:,1]*c[:,0];u=(q[:,0]*c[:,1]-q[:,1]*c[:,0])/det;w=(b[:,0]*q[:,1]-b[:,1]*q[:,0])/det;valid=(u>=-1e-8)&(w>=-1e-8)&(u+w<=1+1e-8)
        assert valid.any(),'Wheel outside staged ground'
        return float(np.max((triangles[:,0,1]*(1-u-w)+triangles[:,1,1]*u+triangles[:,2,1]*w)[valid]))
    folder=OUT/'south-cart'/('rolling-approach-ground-v3' if args.ground_contact else 'rolling-approach-prototype-v2');m=json.loads((folder/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['initial'][0];meshes={n:v for n,v,_ in load(binding)};rows=[]
    for key in m['keys']:
        for wheel in m['wheels']:
            center=np.array(wheel['center']);rotation=Rotation.from_rotvec(np.array(wheel['axis'])*key['signed_roll_distance']/wheel['radius']);v=rotation.apply(meshes[wheel['nodes'][0]]-center)+center+key['translation'];bottom=v[v[:,1].argmin()];height=ground_height(bottom[0],bottom[2]);rows.append(dict(local_tick=key['local_tick'],native_frame=key['native_frame'],wheel=wheel['nodes'][0],bottom_world=bottom.tolist(),ground_height=height,clearance=float(bottom[1]-height)))
    result=dict(status='PASS approximate ground contact; polygonal wheel tolerance0.2' if max(abs(r['clearance'])for r in rows)<.2 else 'REJECT wheel ground contact',model_sha256=m['model_sha256'],terrain_model_sha256=pins['pins']['model.glb'],terrain_transform_evidence='editor-viewport.ts mapRoot quaternion (-sqrt(1/2),0,0,sqrt(1/2)); ground attached to mapRoot',minimum_clearance=min(r['clearance']for r in rows),maximum_clearance=max(r['clearance']for r in rows),samples_over_one_unit=sum(r['clearance']>1 for r in rows),sample_count=len(rows),rows=rows,limits=['Ground artwork plane tested with exact loader frame transform; no inferred raised road added.','Source screen projection alone does not establish contact; axial slide and source wheel phase require separate review.'])
    (folder/'terrain-contact.json').write_text(json.dumps(result,indent=2)+'\n');print({k:v for k,v in result.items()if k!='rows'})
if __name__=='__main__':main()

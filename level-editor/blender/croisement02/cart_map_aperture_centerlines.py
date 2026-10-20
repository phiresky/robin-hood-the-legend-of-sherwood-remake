"""Map independent terminal rim observations to unchanged physical frame surfaces."""
import hashlib,json
import numpy as np
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS


def main():
    root=OUT/'south-cart';op=root/'independent-terminal-aperture-oct20-v1/observation.json'
    assert hashlib.sha256(op.read_bytes()).hexdigest()=='9c2e45f624d727da2325726d65091a480042c4163d0f04d7f90830a2454eb847'
    observation=json.loads(op.read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0]
    vertices,faces=next((v,f)for n,v,f in load(binding)if n=='Physical window frame');projected=vertices@BASIS.T;tri=projected[faces];a=tri[:,0,:2];b=tri[:,1,:2]-a;c=tri[:,2,:2]-a;det=b[:,0]*c[:,1]-b[:,1]*c[:,0];valid=np.abs(det)>1e-10
    rows=[]
    for feature in observation['features']:
        q=np.array(feature['map_xy'])-a;u=np.divide(q[:,0]*c[:,1]-q[:,1]*c[:,0],det,out=np.zeros_like(det),where=valid);v=np.divide(b[:,0]*q[:,1]-b[:,1]*q[:,0],det,out=np.zeros_like(det),where=valid);inside=valid&(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8);hits=np.flatnonzero(inside)
        exact_ray_hit=bool(len(hits))
        if not exact_ray_hit:
            choices=[]
            for first,last in [(0,1),(1,2),(2,0)]:
                start=tri[:,first,:2];direction=tri[:,last,:2]-start;length=np.sum(direction**2,axis=1)
                parameter=np.clip(np.divide(np.sum((np.array(feature['map_xy'])-start)*direction,axis=1),length,out=np.zeros_like(length),where=length>1e-12),0,1)
                closest=start+parameter[:,None]*direction;distance=np.linalg.norm(closest-feature['map_xy'],axis=1)
                nearest=np.flatnonzero(distance<=distance.min()+1e-7)
                for index in nearest:
                    weights=np.zeros(3);weights[first]=1-parameter[index];weights[last]=parameter[index]
                    choices.append((float(distance[index]),int(index),weights))
            minimum=min(x[0]for x in choices)
            error,index,weights=max((x for x in choices if x[0]<=minimum+1e-7),key=lambda x:float((x[2]@vertices[faces[x[1]]])@BASIS[2]))
            assert error<=feature['uncertainty_px'],f'No physical frame within observation interval: {feature["id"]}'
            world=weights@vertices[faces[index]];screen=(world@BASIS.T)[:2]
            rows.append(dict(**feature,world_point=world.tolist(),triangle_index=index,barycentric=weights.tolist(),source_ray_surface_hits=0,exact_ray_hit=False,reprojection_error=float(np.linalg.norm(screen-feature['map_xy'])),mapped_screen=screen.tolist(),mapping_rule='Closest physical frame edge within unchanged observed uncertainty; observation itself is not moved.'))
            continue
        depth=(1-u-v)*tri[:,0,2]+u*tri[:,1,2]+v*tri[:,2,2];index=int(hits[np.argmax(depth[hits])]);weights=np.array([1-u[index]-v[index],u[index],v[index]]);world=weights@vertices[faces[index]];screen=(world@BASIS.T)[:2];assert np.linalg.norm(screen-feature['map_xy'])<1e-7
        rows.append(dict(**feature,world_point=world.tolist(),triangle_index=index,barycentric=weights.tolist(),source_ray_surface_hits=len(hits),exact_ray_hit=True,mapped_screen=screen.tolist(),reprojection_error=float(np.linalg.norm(screen-feature['map_xy']))))
    dest=root/'independent-aperture-centerline-mapping-v2';dest.mkdir(exist_ok=False);report=dict(status='Unchanged physical frame source-ray correspondence; no geometry approval',source_model_sha256=binding['model_sha256'],independent_terminal_observation_sha256=hashlib.sha256(op.read_bytes()).hexdigest(),reference_world_corners=[r['world_point']for r in rows],rows=rows,limits=['Source centerline turn observations are approximate, with3px terminal uncertainty and a flattened top turn.','Screen-extremity labels are only provisional material-point correspondences, as recorded by independent reviewer.','Mapping proves points lie on retained frame surfaces; it does not prove source geometry or early motion.','Observation coordinates remain unchanged. When its central ray misses, the closest physical frame point inside its existing3px uncertainty is recorded explicitly; no geometry edits or uncertainty expansion.']);(dest/'mapping.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['id'],r['world_point'],r['reprojection_error'])for r in rows])

if __name__=='__main__':main()

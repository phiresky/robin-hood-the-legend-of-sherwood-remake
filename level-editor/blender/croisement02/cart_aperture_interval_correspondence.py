"""Select fixed physical rim points within terminal uncertainty across all phases."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args();root=OUT/'south-cart'
    op=root/'independent-observations-oct20-v1/observations.json';tp=root/'independent-terminal-aperture-oct20-v1/observation.json'
    assert hashlib.sha256(op.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7'
    assert hashlib.sha256(tp.read_bytes()).hexdigest()=='9c2e45f624d727da2325726d65091a480042c4163d0f04d7f90830a2454eb847'
    obs=json.loads(op.read_text());terminal=json.loads(tp.read_text());old=json.loads((root/'early-panel-corners-v1/fit.json').read_text());reference=np.array(old['reference_world_corners']);scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0]
    vertices=np.unique(next(v for n,v,f in load(binding)if n=='Physical window frame'),axis=0);uv=(vertices@BASIS.T)[:,:2];candidate_groups=[]
    for i,feature in enumerate(terminal['features']):
        ids=np.flatnonzero(np.linalg.norm(uv-feature['map_xy'],axis=1)<=feature['uncertainty_px']);front={}
        for j in ids:
            key=tuple(np.round(uv[j],3));prior=front.get(key)
            if prior is None or vertices[j]@BASIS[2]>vertices[prior]@BASIS[2]:front[key]=j
        ids=np.array(list(front.values()));chosen={int(ids[np.argmin(np.linalg.norm(vertices[ids]-reference[i],axis=1))])}
        for angle in np.arange(8)*np.pi/4:
            direction=np.array([np.cos(angle),np.sin(angle)]);chosen.add(int(ids[np.argmax((uv[ids]-feature['map_xy'])@direction)]))
        candidate_groups.append(vertices[sorted(chosen)])
    targets=np.array([[f['map_xy']for f in row['features']]for row in obs['frames']],float);unc=np.array([[f['uncertainty_px']for f in row['features']]for row in obs['frames']]);origins=targets.mean(1);relative=targets-origins[:,None,:]
    previous=json.loads((root/'independent-aperture-minimax-v1/report.json').read_text());seeds=np.array([np.r_[Rotation.from_quat(r['rotation']).as_rotvec(),np.array(r['projected_center'])-origins[i]]for i,r in enumerate(previous['rows'])])
    def fit_all(points,initial):
        local=points-points.mean(0);states=[];errors=[]
        for i,seed in enumerate(initial):
            def raw(x):return (Rotation.from_rotvec(x[:3]).apply(local)@BASIS.T)[:,:2]+x[3:]-relative[i]
            def residual(x):
                e=raw(x)/unc[i,:,None];return (e*np.maximum(.1,np.linalg.norm(e,axis=1))[:,None]**5).ravel()
            fit=least_squares(residual,seed,max_nfev=55,ftol=1e-7,xtol=1e-7,gtol=1e-7);states.append(fit.x);errors.append(np.linalg.norm(raw(fit.x),axis=1)/unc[i])
        errors=np.array(errors);return float(np.sum(np.maximum(errors-.98,0)**2)+np.max(errors)**2*.05),np.array(states),errors
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool)
    points=reference.copy();score,states,errors=fit_all(points,seeds);history=[]
    for cycle in range(3):
        improved=False
        for corner in range(4):
            trials=[]
            for candidate in candidate_groups[corner]:
                proposed=points.copy();proposed[corner]=candidate;s,p,e=fit_all(proposed,states);trials.append((s,p,e,proposed))
            best=min(trials,key=lambda x:x[0])
            if best[0]+1e-9<score:score,states,errors,points=best;improved=True
            row=dict(cycle=cycle,corner=corner,score=score,maximum_normalized_error=float(errors.max()),reference_world_points=points.tolist());history.append(row);print(cycle,corner,float(errors.max()),flush=True)
        if not improved:break
    dest=root/'independent-aperture-interval-correspondence-v1';dest.mkdir(exist_ok=False)
    rows=[]
    for i,row in enumerate(obs['frames']):
        rotation=Rotation.from_rotvec(states[i,:3]);projected=(rotation.apply(points-points.mean(0))@BASIS.T)[:,:2]+origins[i]+states[i,3:]
        rows.append(dict(native_frame=row['native_frame'],rotation=rotation.as_quat().tolist(),projected_center=(origins[i]+states[i,3:]).tolist(),observed_corners=targets[i].tolist(),projected_corners=projected.tolist(),uncertainty_px=unc[i].tolist(),normalized_corner_errors=errors[i].tolist()))
    (dest/'report.json').write_text(json.dumps(dict(status='PRIVATE physical point correspondence search; not animation or geometry approval',source_observation_sha256=hashlib.sha256(op.read_bytes()).hexdigest(),terminal_observation_sha256=hashlib.sha256(tp.read_bytes()).hexdigest(),source_model_sha256=binding['model_sha256'],reference_world_corners=points.tolist(),terminal_projected_corners=(points@BASIS.T)[:,:2].tolist(),terminal_errors_px=np.linalg.norm((points@BASIS.T)[:,:2]-np.array([f['map_xy']for f in terminal['features']]),axis=1).tolist(),candidate_counts=[len(g)for g in candidate_groups],rows=rows,history=history,all_observations_in_intervals=bool(np.all(errors<=1)),maximum_normalized_error=float(errors.max()),limits=['Reference points are actual unchanged physical mesh vertices within original terminal3px uncertainty disks.','The same four points are used for all15phases; source observations and uncertainty intervals never change.','Coordinate descent is local and cannot prove global infeasibility.','Rigid aperture fits alone do not establish canopy silhouette, motion continuity, ground support or full cart completeness.']),indent=2)+'\n')

if __name__=='__main__':main()

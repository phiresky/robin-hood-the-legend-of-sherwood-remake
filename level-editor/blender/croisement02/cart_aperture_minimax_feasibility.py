"""Determine independent per-phase rigid aperture feasibility before motion smoothing."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import least_squares,minimize
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT
from cart_panel_surface_points import BASIS


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args()
    root=OUT/'south-cart';op=root/'independent-observations-oct20-v1/observations.json';assert hashlib.sha256(op.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7'
    observations=json.loads(op.read_text());ref=json.loads((root/'independent-aperture-centerline-mapping-v2/mapping.json').read_text());points=np.array(ref['reference_world_corners']);center=points.mean(0);local=points-center;rows=[]
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool)
    for row in observations['frames']:
        targets=np.array([f['map_xy']for f in row['features']],float);unc=np.array([f['uncertainty_px']for f in row['features']]);origin=targets.mean(0);relative=targets-origin
        def errors(x):return (Rotation.from_rotvec(x[:3]).apply(local)@BASIS.T)[:,:2]+x[3:5]-relative
        def constraints(x):return x[5]**2-np.sum(errors(x)**2,axis=1)/unc**2
        trials=[]
        for rv in Rotation.random(12,random_state=73).as_rotvec():
            fit=least_squares(lambda x:errors(x).ravel(),np.r_[rv,0.,0.],max_nfev=100)
            initial=np.r_[fit.x,max(np.linalg.norm(errors(fit.x),axis=1)/unc)]
            result=minimize(lambda x:x[5],initial,method='SLSQP',bounds=[(None,None)]*5+[(0,None)],constraints=[dict(type='ineq',fun=constraints)],options=dict(maxiter=200,ftol=1e-11))
            measured=float(max(np.linalg.norm(errors(result.x),axis=1)/unc));trials.append((measured,result))
        measured,best=min(trials,key=lambda t:t[0]);rotation=Rotation.from_rotvec(best.x[:3]);projected=errors(best.x)+targets
        item=dict(native_frame=row['native_frame'],source_sha256=row['source_sha256'],rotation=rotation.as_quat().tolist(),reference_center=center.tolist(),projected_center=(origin+best.x[3:5]).tolist(),projected_corners=projected.tolist(),observed_corners=targets.tolist(),uncertainty_px=unc.tolist(),corner_errors_px=np.linalg.norm(errors(best.x),axis=1).tolist(),maximum_normalized_error=measured,all_corners_in_intervals=measured<=1,optimizer_success=bool(best.success),optimizer_message=best.message,orientation_search_seeds=12)
        rows.append(item);print(item['native_frame'],measured,item['optimizer_success'],flush=True)
    dest=root/'independent-aperture-minimax-centerline-v2';dest.mkdir(exist_ok=False)
    (dest/'report.json').write_text(json.dumps(dict(status='PRIVATE per-frame rigid aperture feasibility, not a motion candidate',source_observations_sha256=hashlib.sha256(op.read_bytes()).hexdigest(),reference_world_corners=points.tolist(),source_model_sha256=ref['source_model_sha256'],rows=rows,limits=['All observed uncertainties retained exactly.','No shared-body, support, canopy, interpolation or phase continuity verification in this necessary aperture test.','Multiple orientation seeds reduce local-minimum risk but failure does not constitute a global impossibility proof.','Physical points are mapped from independent terminal centerline observations; bottom point is0.109px from observed center, inside unchanged3px uncertainty.','No geometry, textures or published behavior changed.']),indent=2)+'\n')

if __name__=='__main__':main()

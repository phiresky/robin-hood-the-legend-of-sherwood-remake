"""Test a common rigid pose against independently observed aperture and hub intervals."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args();root=OUT/'south-cart'
    ap=root/'independent-observations-oct20-v1/observations.json';hp=root/'independent-wheel-body-observations-oct20-v1/observations.json';assert hashlib.sha256(ap.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7';assert hashlib.sha256(hp.read_bytes()).hexdigest()=='5bb381d15cd98193a61aacc74066ba88d91a7cc749fdb3f9ac424760b83a4627'
    aperture=json.loads(ap.read_text());hubobs=json.loads(hp.read_text());reference=json.loads((root/'independent-aperture-edge-correspondence-v2/report.json').read_text());points=np.array(reference['reference_world_corners']);body=json.loads((root/'independent-aperture-shared-body-fit-v3/report.json').read_text());pivot=np.array(body['pivot']);receiver=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());hubs=[(n,v,f)for n,v,f in load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']))if n.startswith('Hub ')];assert len(hubs)==4
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool);rows=[]
    for observed in hubobs['frames']:
        if not observed['hubs']:continue
        frame=observed['native_frame'];a=next(r for r in aperture['frames']if r['native_frame']==frame);targets=np.array([f['map_xy']for f in a['features']]);unc=np.array([f['uncertainty_px']for f in a['features']]);origin=targets.mean(0)
        def projected(x,vertices):return (Rotation.from_rotvec(x[:3]).apply(vertices-pivot)@BASIS.T)[:,:2]+origin+x[3:5]
        def ratios(x):
            values=list(np.linalg.norm(projected(x,points)-targets,axis=1)/unc)
            transformed=[(projected(x,v),f)for _,v,f in hubs]
            for h in observed['hubs']:values.append(min(distance(np.array(h['map_xy']),uv,f)for uv,f in transformed)/h['uncertainty_px'])
            return np.array(values)
        seeds=[]
        for manifest in [body,receiver]:
            key=next(k for k in manifest['keys']if k['native_frame']==frame);rot=Rotation.from_quat(key['rotation']);pos=rot.apply(pivot-manifest['pivot'])+key['translation'];seeds.append(np.r_[rot.as_rotvec(),BASIS[:2]@pos-origin])
        trials=[]
        for seed in seeds:
            seed=np.r_[seed,max(ratios(seed))]
            result=minimize(lambda x:x[5],seed,method='SLSQP',bounds=[(None,None)]*5+[(0,None)],constraints=[dict(type='ineq',fun=lambda x:x[5]**2-ratios(x)**2)],options=dict(maxiter=120,ftol=1e-8));values=ratios(result.x);trials.append((float(values.max()),result,values))
        maximum,result,values=min(trials,key=lambda x:x[0]);rotation=Rotation.from_rotvec(result.x[:3]);row=dict(native_frame=frame,rotation=rotation.as_quat().tolist(),projected_pivot=(origin+result.x[3:5]).tolist(),aperture_normalized_errors=values[:4].tolist(),hub_surface_normalized_distances=values[4:].tolist(),maximum_normalized_error=maximum,passes_all_observed_intervals=maximum<=1,optimizer_success=bool(result.success),optimizer_message=result.message);rows.append(row);print(frame,maximum,row['passes_all_observed_intervals'],flush=True)
    dest=root/'combined-aperture-hub-rigid-feasibility-v2';dest.mkdir(exist_ok=False);(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE common rigid pose hypothesis feasibility; attachment not established',source_model_sha256=cm['model_sha256'],aperture_observations_sha256=hashlib.sha256(ap.read_bytes()).hexdigest(),hub_observations_sha256=hashlib.sha256(hp.read_bytes()).hexdigest(),pivot=pivot.tolist(),rows=rows,limits=['Testing the existing common-body hypothesis is not asserting source wheels are attached rigidly to panel or canopy.','A hub interval may intersect any projected physical hub surface; neither hidden-surface visibility nor semantic identity is established.','No rim extents, source texture, complete silhouette, continuous motion or ground-support qualification.','A locally failing fit is not a global impossibility proof.','All observed uncertainty intervals remain unchanged; no geometry or published motion edited.']),indent=2)+'\n')

if __name__=='__main__':main()

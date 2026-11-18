"""Fit a shared rigid body to independent aperture intervals and terminal continuity."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import least_squares, minimize
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args()
    root=OUT/'south-cart';source=root/'independent-observations-oct20-v1/observations.json'
    assert hashlib.sha256(source.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7'
    observed=json.loads(source.read_text());reference=json.loads((root/'independent-aperture-interval-correspondence-v1/report.json').read_text());corners=np.array(reference['reference_world_corners']);late=json.loads((root/'panel-led-rest-candidate-v2/manifest.json').read_text());pivot=np.array(late['pivot']);early=json.loads((root/'window-panel-motion-early-v2/manifest.json').read_text())
    cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']));v=np.unique(np.concatenate([v for n,v,f in objects if n in late['parts']]),axis=0);support=v[ConvexHull(v).vertices]-pivot
    frames=list(range(73,88));names=['aperture_top','aperture_right','aperture_bottom','aperture_left'];targets=[];uncertainty=[]
    for frame in frames:
        row=next(r for r in observed['frames']if r['native_frame']==frame);features={f['id']:f for f in row['features']};targets.append([features[n]['map_xy']for n in names]);uncertainty.append([features[n]['uncertainty_px']for n in names])
    targets=np.array(targets);uncertainty=np.array(uncertainty)
    def state(k,source_pivot):
        r=Rotation.from_quat(k['rotation']);pos=r.apply(pivot-source_pivot)+k['translation'];return np.r_[r.as_rotvec(),BASIS[:2]@pos]
    initial=np.array([state(next(k for k in early['keys']if k['native_frame']==f),np.array(early['pivot']))for f in frames]);fixed=np.array([state(next(k for k in late['keys']if k['native_frame']==f),pivot)for f in [88,89,90]])
    def projection(params):
        return np.array([(Rotation.from_rotvec(row[:3]).apply(corners-pivot)@BASIS.T)[:,:2]+row[3:]for row in params])
    def residual(x):
        params=x.reshape(-1,5);delta=projection(params)-targets;length=np.linalg.norm(delta,axis=2);outside=np.maximum(0,length-uncertainty);direction=delta/np.maximum(length[:,:,None],1e-12)
        normalized=delta/uncertainty[:,:,None];bounded=direction*(outside/uncertainty)[:,:,None]
        allstate=np.vstack([params,fixed]);acc=np.diff(allstate,n=2,axis=0);velocity=np.diff(allstate,axis=0)
        return np.r_[bounded.ravel()*8,normalized.ravel()*.08,(acc[:,:3]*8).ravel(),(acc[:,3:]*.08).ravel(),(velocity[:,:3]*.15).ravel()]
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool)
    selected=[];previous=fixed[0].copy()
    center=corners.mean(0);normal=np.linalg.svd(corners-center,full_matrices=False)[2][-1]
    reflection=np.eye(3)-2*np.outer(normal,normal);depth_reflection=np.eye(3)-2*np.outer(BASIS[2],BASIS[2])
    for index in reversed(range(len(frames))):
        observed_seed=reference['rows'][index];q=Rotation.from_quat(observed_seed['rotation']);mirror=Rotation.from_matrix(depth_reflection@q.as_matrix()@reflection)
        rotations=[q,mirror,Rotation.from_rotvec(previous[:3]),Rotation.from_rotvec(initial[index,:3])]
        def uv(x):return (Rotation.from_rotvec(x[:3]).apply(corners-pivot)@BASIS.T)[:,:2]+x[3:]
        def guard(x):return ((uncertainty[index]*.99)**2-np.sum((uv(x)-targets[index])**2,axis=1))
        def cost(x):return float(np.sum((Rotation.from_rotvec(x[:3])*Rotation.from_rotvec(previous[:3]).inv()).as_rotvec()**2)+.0001*np.sum((uv(x)-targets[index])**2))
        trials=[]
        for rot in rotations:
            pos=targets[index].mean(0)-(rot.apply(corners-pivot)@BASIS.T)[:,:2].mean(0);seed=np.r_[rot.as_rotvec(),pos]
            fit=minimize(cost,seed,method='SLSQP',constraints=[dict(type='ineq',fun=guard)],options=dict(maxiter=200,ftol=1e-10));error=float(np.max(np.linalg.norm(uv(fit.x)-targets[index],axis=1)/uncertainty[index]))
            if error<=1:trials.append((cost(fit.x),fit.x,error))
        assert trials,f'No continuous branch found at{frames[index]}'
        _,best,error=min(trials,key=lambda x:x[0]);selected.append(best);previous=best
        print('branch',frames[index],error,flush=True)
    initial=np.array(selected[::-1])
    def objective(x):
        params=x.reshape(-1,5);delta=(projection(params)-targets)/uncertainty[:,:,None]
        state=np.vstack([params,fixed]);acc=np.diff(state,n=2,axis=0)
        return float(np.sum(delta**2)*.005+np.sum((acc[:,:3]*8)**2)+np.sum((acc[:,3:]*.08)**2))
    def constraints(x):
        delta=projection(x.reshape(-1,5))-targets
        return ((uncertainty*.995)**2-np.sum(delta**2,axis=2)).ravel()
    fit=minimize(objective,initial.ravel(),method='SLSQP',constraints=[dict(type='ineq',fun=constraints)],options=dict(maxiter=500,ftol=1e-10))
    params=fit.x.reshape(-1,5);projected=projection(params);keys=[]
    for index,frame in enumerate(frames):
        rot=Rotation.from_rotvec(params[index,:3]);pos=BASIS[:2].T@params[index,3:];minimum=float((rot.apply(support)+pos)[:,1].min());pos-=BASIS[2]*minimum/BASIS[2,1]
        errors=np.linalg.norm(projected[index]-targets[index],axis=1)
        keys.append(dict(native_frame=frame,rotation=rot.as_quat().tolist(),translation=pos.tolist(),observed_corners=targets[index].tolist(),projected_corners=projected[index].tolist(),uncertainty_px=uncertainty[index].tolist(),corner_errors_px=errors.tolist(),all_corners_in_intervals=bool(np.all(errors<=uncertainty[index])),ground_minimum=float((rot.apply(support)+pos)[:,1].min())))
    dest=root/'independent-aperture-shared-body-fit-v3';dest.mkdir(exist_ok=False)
    report=dict(status='PRIVATE shared-body pose hypothesis from independent aperture intervals; full source silhouette unverified',source_observations_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),source_model_sha256=cm['model_sha256'],late_model_sha256=late['model_sha256'],parts=late['parts'],pivot=pivot.tolist(),position=cm['position'],keys=keys+late['keys'],optimizer_success=bool(fit.success),optimizer_message=fit.message,all_independent_corners_in_intervals=all(k['all_corners_in_intervals']for k in keys),maximum_normalized_corner_error=float(max(max(np.array(k['corner_errors_px'])/k['uncertainty_px'])for k in keys)),limits=['Independent aperture intervals constrain only the panel; no independent canopy contour is available.','All24parts share one rigid transform, preserving their relative joints; this is a coherent hypothesis, not established early source geometry.','Ray translation enforces flat-ground support for the complete shared body and never separates panel from canopy.','Early73–87 poses join fixed88–99 keys; interpolation/support still requires saved-model qualification.','Six excluded parts, cask and pre73 motion are unresolved.','No geometry, texture or canonical animation was changed.'])
    (dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k]for k in ['optimizer_success','optimizer_message','all_independent_corners_in_intervals','maximum_normalized_corner_error']},indent=2),flush=True)

if __name__=='__main__':main()

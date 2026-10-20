"""Test a common rigid pose against independently observed aperture and hub intervals."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--axis',required=True,choices=['0-1','1-2','2-3','3-0']);parser.add_argument('--negative-only',action='store_true');args=parser.parse_args();root=OUT/'south-cart'
    ap=root/'independent-observations-oct20-v1/observations.json';hp=root/'independent-wheel-body-observations-oct20-v1/observations.json';assert hashlib.sha256(ap.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7';assert hashlib.sha256(hp.read_bytes()).hexdigest()=='5bb381d15cd98193a61aacc74066ba88d91a7cc749fdb3f9ac424760b83a4627'
    aperture=json.loads(ap.read_text());hubobs=json.loads(hp.read_text());late_path=root/'independent-wheel-late-observations-oct20-v1/observations.json';assert hashlib.sha256(late_path.read_bytes()).hexdigest()=='fdf0eccf6de439353a4c154396d96337ee9f213e443fb62add970e606387d664';late=json.loads(late_path.read_text());hubobs['frames'] += [dict(r,hubs=r['features'])for r in late['frames']];correction_path=OUT.parent/'cart-wheel78-rim-recheck-oct20-v1/correction.json';assert hashlib.sha256(correction_path.read_bytes()).hexdigest()=='c6298f14665837e8aef181ff5b81477baee284be497964d11eb6aabe0b68468e';correction=json.loads(correction_path.read_text());reference=json.loads((root/'independent-aperture-edge-correspondence-v2/report.json').read_text());points=np.array(reference['reference_world_corners']);body=json.loads((root/'independent-aperture-shared-body-fit-v3/report.json').read_text());pivot=np.array(body['pivot']);receiver=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']));hubs=[(n,v,f)for n,v,f in objects if n.startswith('Hub ')];wheels=[(n,v)for n,v,f in objects if n.startswith('Wheel ')];assert len(hubs)==4
    ends=[int(x)for x in args.axis.split('-')];hinge=np.array([next(v for n,v,f in objects if n==f'Broken panel support joint {i}').mean(0)for i in ends]);axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis)
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool);rows=[]
    previous=next(k for k in body['keys']if k['native_frame']==88);previous_rotation=Rotation.from_quat(previous['rotation']);previous_angle=0.;minimax=json.loads((root/'combined-aperture-hub-rigid-feasibility-v3/report.json').read_text());normal=np.linalg.svd(points-points.mean(0),full_matrices=False)[2][-1];reflection=np.eye(3)-2*np.outer(normal,normal);depth_reflection=np.eye(3)-2*np.outer(BASIS[2],BASIS[2])
    for observed in sorted([r for r in hubobs['frames']if r['native_frame']<88],key=lambda r:-r['native_frame']):
        if not observed['hubs']:continue
        frame=observed['native_frame'];a=next((r for r in aperture['frames']if r['native_frame']==frame),None);targets=np.array([f['map_xy']for f in a['features']])if a else np.empty((0,2));unc=np.array([f['uncertainty_px']for f in a['features']])if a else np.empty(0);origin=targets.mean(0)if a else np.mean([h['map_xy']for h in observed['hubs']],axis=0)
        def projected(x,vertices):
            if vertices is points:vertices=Rotation.from_rotvec(axis*x[5]).apply(vertices-hinge[0])+hinge[0]
            return (Rotation.from_rotvec(x[:3]).apply(vertices-pivot)@BASIS.T)[:,:2]+origin+x[3:5]
        def ratios(x):
            values=list(np.linalg.norm(projected(x,points)-targets,axis=1)/unc)if a else []
            transformed=[(projected(x,v),f)for _,v,f in hubs]
            for index,h in enumerate(observed['hubs']):
                required=['Hub 0 1','Hub 71.1439847602045 1'][index];v,f=next((v,f)for (n,_,_),(v,f)in zip(hubs,transformed)if n==required);values.append(distance(np.array(h['map_xy']),v,f)/h['uncertainty_px'])
            if frame==78:
                bounds=[np.array([projected(x,v)[:,0].min(),projected(x,v)[:,0].max()])for n,v in wheels if n=='Wheel 0 1'];scores=[np.abs(b-correction['corrected_extent_map_x'])/correction['corrected_endpoint_uncertainty_px']for b in bounds];values.extend(min(scores,key=lambda r:r.max()))
            return np.array(values)
        seeds=[]
        for manifest in [body,receiver]:
            key=next(k for k in manifest['keys']if k['native_frame']==frame);rot=Rotation.from_quat(key['rotation']);pos=rot.apply(pivot-manifest['pivot'])+key['translation'];seeds.append(np.r_[rot.as_rotvec(),BASIS[:2]@pos-origin,previous_angle])
        frozen=next(r for r in minimax['rows']if r['native_frame']==frame);q=Rotation.from_quat(frozen['rotation']);mirror=Rotation.from_matrix(depth_reflection@q.as_matrix()@reflection)
        for r in [q,mirror,previous_rotation]:
            pos=targets.mean(0)-(r.apply(points-pivot)@BASIS.T)[:,:2].mean(0);seeds.append(np.r_[r.as_rotvec(),pos-origin,previous_angle])
        def cost(x):return float(np.sum((Rotation.from_rotvec(x[:3])*previous_rotation.inv()).as_rotvec()**2)+.3*(x[5]-previous_angle)**2+.00001*np.sum(ratios(x)**2))
        trials=[]
        for seed in seeds:
            result=minimize(cost,seed,method='SLSQP',bounds=[(None,None)]*5+[(-np.pi/2,0 if args.negative_only else np.pi/2)],constraints=[dict(type='ineq',fun=lambda x:.999**2-ratios(x)**2)],options=dict(maxiter=200,ftol=1e-10));values=ratios(result.x);trials.append((float(values.max()),cost(result.x),result,values))
        feasible=[t for t in trials if t[0]<=1]
        maximum,_,result,values=min(feasible,key=lambda t:t[1])if feasible else min(trials,key=lambda t:t[0]);rotation=Rotation.from_rotvec(result.x[:3]);step=float(np.rad2deg((rotation*previous_rotation.inv()).magnitude()));row=dict(native_frame=frame,panel_hinge_angle_radians=float(result.x[5]),rotation=rotation.as_quat().tolist(),projected_pivot=(origin+result.x[3:5]).tolist(),aperture_normalized_errors=values[:4].tolist(),hub_surface_normalized_distances=values[4:6].tolist(),corrected_rim_normalized_errors=values[-2:].tolist()if frame==78 else [],maximum_normalized_error=maximum,passes_all_observed_intervals=maximum<=1,rotation_to_next_frame_degrees=step,optimizer_success=bool(result.success),optimizer_message=result.message);rows.append(row);print(args.axis,frame,maximum,step,'hinge',float(np.rad2deg(result.x[5])),flush=True)
        if not feasible:break
        previous_rotation=rotation;previous_angle=float(result.x[5])
    dest=root/(f'joint-landmark-fit-{args.axis}-negative-v1'if args.negative_only else f'joint-landmark-fit-{args.axis}-v1');dest.mkdir(exist_ok=False);(dest/'report.json').write_text(json.dumps(dict(status='PRIVATE landmark-constrained panel hinge hypothesis; attachment and collisions not qualified',source_model_sha256=cm['model_sha256'],aperture_observations_sha256=hashlib.sha256(ap.read_bytes()).hexdigest(),hub_observations_sha256=hashlib.sha256(hp.read_bytes()).hexdigest(),late_hub_observations_sha256=hashlib.sha256(late_path.read_bytes()).hexdigest(),rim_correction_sha256=hashlib.sha256(correction_path.read_bytes()).hexdigest(),pivot=pivot.tolist(),hinge_world=hinge.tolist(),hinge_axis=axis.tolist(),support_axis_ids=ends,rows=sorted(rows,key=lambda r:r['native_frame']),complete_75_to_87=len(rows)==13 and all(r['passes_all_observed_intervals']for r in rows),limits=['Panel/aperture share a rigid transform about the named retained support-edge axis, then the body transform; line contact is exact by construction. Actual retained supports releasing elsewhere and surface collisions remain unverified.','Tests a consistent physical association to the two upper model hubs through all phases; this is a geometry hypothesis, not source attachment proof. Hidden-surface visibility remains unqualified.','Only corrected phase78 left horizontal rim bounds are included; other coarse boxes remain unqualified. No source texture, complete silhouette, continuous motion or ground-support qualification.','A locally failing fit is not a global impossibility proof.','All observed uncertainty intervals remain unchanged; no geometry or published motion edited.']),indent=2)+'\n')

if __name__=='__main__':main()

"""Test contact-preserving panel/support-edge hypotheses using corrected source curves."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.optimize import minimize, differential_evolution
from scipy.spatial import ConvexHull
from scipy.ndimage import distance_transform_edt,map_coordinates
from PIL import Image
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--panel-only',action='store_true');parser.add_argument('--edge',nargs=2,type=int,required=True);args=parser.parse_args();root=OUT/'south-cart'
    ap=root/'independent-observations-oct20-v1/observations.json';hp=root/'independent-wheel-body-observations-oct20-v1/observations.json';assert hashlib.sha256(ap.read_bytes()).hexdigest()=='dee23e192d2322cc0c3ba6094362b484113492b701ba3c1ce3d7e6bac69d0cd7';assert hashlib.sha256(hp.read_bytes()).hexdigest()=='5bb381d15cd98193a61aacc74066ba88d91a7cc749fdb3f9ac424760b83a4627'
    aperture=json.loads(ap.read_text());hubobs=json.loads(hp.read_text());late_path=root/'independent-wheel-late-observations-oct20-v1/observations.json';assert hashlib.sha256(late_path.read_bytes()).hexdigest()=='fdf0eccf6de439353a4c154396d96337ee9f213e443fb62add970e606387d664';late=json.loads(late_path.read_text());hubobs['frames'] += [dict(r,hubs=r['features'])for r in late['frames']];correction_path=OUT.parent/'cart-wheel78-rim-recheck-oct20-v1/correction.json';assert hashlib.sha256(correction_path.read_bytes()).hexdigest()=='c6298f14665837e8aef181ff5b81477baee284be497964d11eb6aabe0b68468e';correction=json.loads(correction_path.read_text());reference=json.loads((root/'independent-aperture-edge-correspondence-v2/report.json').read_text());points=np.array(reference['reference_world_corners']);body=json.loads((root/'independent-aperture-shared-body-fit-v3/report.json').read_text());pivot=np.array(body['pivot']);receiver=json.loads((root/'receiver-early-trajectory-candidate-v1/manifest.json').read_text());cm=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=cm['model_sha256'],position=cm['position']));hubs=[(n,v,f)for n,v,f in objects if n.startswith('Hub ')];wheels=[(n,v)for n,v,f in objects if n.startswith('Wheel ')];assert len(hubs)==4
    from cart_panel_support_contacts import contacts
    contact_rows=contacts(objects);selected=[contact_rows[i]for i in args.edge]
    assert all(max(r['panel_surface_distance'],r['joint_surface_distance'])<.001 for r in selected),selected
    hinge=np.array([r['world']for r in selected]);axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis)
    patch=json.loads((root/'panel-contact-patch-diagnostic-v1.json').read_text());assert patch['model_sha256']==cm['model_sha256'];patch_direction=np.array(patch['patch_direction_world'])
    parameter_bounds=[(None,None)]*5+[(-np.pi,np.pi),(-1.2,0),(-1.2,1.2)]
    def posed_hinge(x):
        points=hinge+np.array(x[6:8])[:,None]*patch_direction;direction=points[1]-points[0];direction/=np.linalg.norm(direction);return points,direction
    frame_vertices,frame_faces=next((v,f)for n,v,f in objects if n=='Physical window frame')
    projected_frame=frame_vertices@BASIS.T
    ring=np.array([[1048,872],[1059,880],[1050,893],[1034,884],[1047,875],[1056,881],[1049,889],[1038,883]])
    corners=[]
    for xy in ring:
        error=np.linalg.norm(projected_frame[:,:2]-xy,axis=1)
        ids=np.where(error<.002)[0]
        assert len(ids), (xy,error.min())
        corners.append((frame_vertices[ids[np.argmax(projected_frame[ids,2])]],frame_vertices[ids[np.argmin(projected_frame[ids,2])]]))
    rim_vertices=np.array([v[0]for v in corners]+[v[1]for v in corners]);rim_faces=[]
    for i in range(4):
        j=(i+1)%4
        for q in [(i,j,4+j,4+i),(8+i,12+i,12+j,8+j),(i,8+i,8+j,j),(4+i,4+j,12+j,12+i)]:
            rim_faces.extend([(q[0],q[1],q[2]),(q[0],q[2],q[3])])
    rim_faces=np.array(rim_faces)
    area=lambda v,f:np.linalg.norm(np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]]),axis=1).sum()/2
    coarse_area=area(rim_vertices,rim_faces);full_area=area(frame_vertices,frame_faces)
    assert abs(coarse_area/full_area-1)<.0001,(coarse_area,full_area)
    rim_centerline=np.array([(rim_vertices[i]+rim_vertices[i+4])/2 for i in range(4)])
    def sampled(ring):
        return np.concatenate([ring[i][None,:]*(1-np.arange(8)[:,None]/8)+ring[(i+1)%len(ring)][None,:]*(np.arange(8)[:,None]/8)for i in range(len(ring))])
    def boundary_samples(ring):
        closed=np.vstack([ring,ring[0]]);lengths=np.linalg.norm(np.diff(closed,axis=0),axis=1);cumulative=np.r_[0,np.cumsum(lengths)];t=np.arange(96)*cumulative[-1]/96;return np.array([np.interp(t,cumulative,closed[:,i])for i in range(2)]).T
    def curve_distances(points,ring):
        a=ring;b=np.roll(ring,-1,axis=0);d=b-a;delta=points[:,None,:]-a[None,:,:];t=np.clip(np.sum(delta*d[None,:,:],axis=2)/np.maximum(np.sum(d*d,axis=1),1e-12)[None,:],0,1);return np.min(np.linalg.norm(delta-t[:,:,None]*d[None,:,:],axis=2),axis=1)
    junction_packet=OUT.parent/'cart-crossbar-observations-oct20-v1/observations.json'
    assert all(r['junction_xy']is None for r in json.loads(junction_packet.read_text())['observations'])
    sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool);rows=[]
    correction_folder=root/'rim-source-curve-trace-oct20-v1';curve_path=correction_folder/'observations-corrected.json';curve_review=json.loads((correction_folder/'self-review.json').read_text());assert hashlib.sha256(curve_path.read_bytes()).hexdigest()==curve_review['observations_sha256'];curve_data=json.loads(curve_path.read_text());aperture={'frames':[dict(native_frame=r['native_frame'],features=[dict(map_xy=xy,uncertainty_px=r['uncertainty_px'])for xy in r['centerline_map_xy']])for r in curve_data['frames']]}
    prior_path=root/'corrected-rim-curve-hub-fit-v2/report.json';prior=json.loads(prior_path.read_text());assert prior['complete_73_to_87'];assert prior['corrected_source_curves_sha256']==hashlib.sha256(curve_path.read_bytes()).hexdigest();rows=[r for r in prior['rows']if r['native_frame']>=79];previous=min(rows,key=lambda r:r['native_frame']);previous_rotation=Rotation.from_quat(previous['rotation']);minimax=json.loads((root/'combined-aperture-hub-rigid-feasibility-v3/report.json').read_text());normal=np.linalg.svd(points-points.mean(0),full_matrices=False)[2][-1];reflection=np.eye(3)-2*np.outer(normal,normal);depth_reflection=np.eye(3)-2*np.outer(BASIS[2],BASIS[2])
    arc_path=root/'wheel-rim-source-audit-oct20-v1/observations.json';arc_review=json.loads((arc_path.parent/'self-review.json').read_text());assert hashlib.sha256(arc_path.read_bytes()).hexdigest()==arc_review['observations_sha256'];arcs=json.loads(arc_path.read_text())['frames']
    source_folder=root/'independent-observation-input-oct20-v1';source_meta=json.loads((source_folder/'source-metadata.json').read_text())
    wheels=[(n,np.unique(v,axis=0))for n,v in wheels]
    wheel_packet=json.loads((root/'isolated-wheel-plane-diagnostic-v5/right-arc-observations.json').read_text())
    wheel_pose=json.loads((root/'isolated-wheel-plane-diagnostic-v5/report.json').read_text())['rigid_wheel_pair']
    for observed in [r for r in hubobs['frames']if r['native_frame']==78]:
        # No hub landmarks are visible73/74; fit the source rim only there.
        frame=observed['native_frame'];a=next((r for r in aperture['frames']if r['native_frame']==frame),None);targets=np.array([f['map_xy']for f in a['features']])if a else np.empty((0,2));unc=np.array([f['uncertainty_px']for f in a['features']])if a else np.empty(0);origin=targets.mean(0)if a else np.mean([h['map_xy']for h in observed['hubs']],axis=0)
        source=next(r for r in source_meta['frames']if r['native_frame']==frame);source_path=source_folder/source['path'];assert hashlib.sha256(source_path.read_bytes()).hexdigest()==source['sha256'];alpha=np.array(Image.open(source_path).convert('RGBA'))[:,:,3];absence=distance_transform_edt(alpha==0);sprite_origin=np.array(source['full_map_origin'])
        def projected(x,vertices):return (Rotation.from_rotvec(x[:3]).apply(vertices-pivot)@BASIS.T)[:,:2]+origin+x[3:5]
        def ratios(x):
            contact_points,contact_axis=posed_hinge(x);rim=projected(x,Rotation.from_rotvec(contact_axis*x[5]).apply(rim_centerline-contact_points[0])+contact_points[0]);values=list(curve_distances(sampled(rim),targets)/unc[0])+list(curve_distances(sampled(targets),rim)/unc[0])if a else []
            transformed=[(projected(x,v),f)for _,v,f in hubs]
            for index,h in enumerate([] if args.panel_only else observed['hubs']):
                required=['Hub 0 1','Hub 71.1439847602045 1'][index];v,f=next((v,f)for (n,_,_),(v,f)in zip(hubs,transformed)if n==required);values.append(distance(np.array(h['map_xy']),v,f)/h['uncertainty_px'])
            if frame==78 and not args.panel_only:
                bounds=[np.array([projected(x,v)[:,0].min(),projected(x,v)[:,0].max()])for n,v in wheels if n=='Wheel 0 1'];scores=[np.abs(b-correction['corrected_extent_map_x'])/correction['corrected_endpoint_uncertainty_px']for b in bounds];values.extend(min(scores,key=lambda r:r.max()))
            arc=next((r for r in arcs if r['native_frame']==frame),None)
            if arc:
                vertices=next(v for n,v in wheels if n==arc['part_hypothesis']);uv=projected(x,vertices);hull=uv[ConvexHull(uv).vertices];values.extend(curve_distances(np.array(arc['points_map_xy']),hull)/arc['uncertainty_px'])
            if frame==78:
                for name,key in [('Wheel 0 1','left_upper_arc_sprite_xy'),('Wheel 71.1439847602045 1','right_arc_sprite_xy')]:
                    vertices=next(v for n,v in wheels if n==name);uv=projected(x,vertices);hull=uv[ConvexHull(uv).vertices];values.extend(curve_distances(np.array(wheel_packet[key])+sprite_origin,hull)/wheel_packet['uncertainty_px'])
            for name,vertices in wheels:
                if name not in ['Wheel 0 1','Wheel 71.1439847602045 1']:continue
                uv=projected(x,vertices);hull=uv[ConvexHull(uv).vertices];boundary=boundary_samples(hull)-sprite_origin;values.extend(map_coordinates(absence,[boundary[:,1],boundary[:,0]],order=1,mode='constant',cval=100)/2)
            return np.array(values)
        prior_contact=next(r for r in json.loads((root/'corrected-contact-panel-edge-0-1-front-fit-v3/report.json').read_text())['rows']if r['native_frame']==78)
        seeds=[np.r_[Rotation.from_quat(prior_contact['rotation']).as_rotvec(),np.array(prior_contact['projected_pivot'])-origin,prior_contact['panel_angle_radians'],-.6,0]]
        for manifest in []:
            key=next((k for k in manifest['keys']if k['native_frame']==frame),None)
            if key is None:continue
            rot=Rotation.from_quat(key['rotation']);pos=rot.apply(pivot-manifest['pivot'])+key['translation'];seeds.append(np.r_[rot.as_rotvec(),BASIS[:2]@pos-origin])
        frozen=next((r for r in minimax['rows']if r['native_frame']==frame),previous);q=Rotation.from_quat(frozen['rotation']);mirror=Rotation.from_matrix(depth_reflection@q.as_matrix()@reflection)
        for r in []:
            pos=targets.mean(0)-(r.apply(points-pivot)@BASIS.T)[:,:2].mean(0);seeds.append(np.r_[r.as_rotvec(),pos-origin])
        def cost(x):return float(np.sum((Rotation.from_rotvec(x[:3])*previous_rotation.inv()).as_rotvec()**2)+.00001*np.sum(ratios(x)**2))
        trials=[]
        for seed in seeds:
            warm=minimize(lambda x:float(np.sum(np.maximum(ratios(x)-.99,0)**2)),seed,method='Powell',bounds=parameter_bounds,options=dict(maxiter=100,xtol=1e-6,ftol=1e-8));seed=warm.x
            minimax_result=minimize(lambda x:x[8],np.r_[seed,max(ratios(seed))],method='SLSQP',bounds=parameter_bounds+[(0,None)],constraints=[dict(type='ineq',fun=lambda x:x[8]**2-ratios(x[:8])**2)],options=dict(maxiter=300,ftol=1e-10));seed=minimax_result.x[:8];minimax_result.x=seed;warm_values=ratios(seed);trials.append((float(warm_values.max()),cost(seed),minimax_result,warm_values))
            result=minimize(cost,seed,method='SLSQP',bounds=parameter_bounds,constraints=[dict(type='ineq',fun=lambda x:.999**2-ratios(x)**2)],options=dict(maxiter=200,ftol=1e-10));values=ratios(result.x);trials.append((float(values.max()),cost(result.x),result,values))
        feasible=[t for t in trials if t[0]<=1]
        maximum,_,result,values=min(feasible,key=lambda t:t[1])if feasible else min(trials,key=lambda t:t[0]);rotation=Rotation.from_rotvec(result.x[:3]);step=float(np.rad2deg((rotation*previous_rotation.inv()).magnitude()));row=dict(native_frame=frame,hinge_world=posed_hinge(result.x)[0].tolist(),contact_patch_scalars=result.x[6:8].tolist(),panel_angle_radians=float(result.x[5]),rotation=rotation.as_quat().tolist(),projected_pivot=(origin+result.x[3:5]).tolist(),aperture_normalized_errors=values[:32+len(targets)*8].tolist(),hub_surface_normalized_distances=values[32+len(targets)*8:].tolist(),corrected_rim_normalized_errors=values[-2:].tolist()if frame==78 else [],maximum_normalized_error=maximum,passes_all_observed_intervals=maximum<=1,rotation_to_next_frame_degrees=step,optimizer_success=bool(result.success),optimizer_message=result.message);rows.append(row);print(frame,maximum,step,flush=True)
        if not feasible:break
        previous_rotation=rotation
    dest=root/(f'corrected-contact-panel-patch-{args.edge[0]}-{args.edge[1]}-front-fit-v4');dest.mkdir(exist_ok=False);(dest/'report.json').write_text(json.dumps(dict(rim_model_observation="Mid-width centerline on actual terminal-facing front rim surface; no mid-depth or arbitrary offset",verified_patch_domain=patch,selected_contact_surface_checks=selected,hinge_world=hinge.tolist(),axis_supports=args.edge,exact_axis_contact_preserved=True,mechanism_approved=False,geometry_changed=False,wheel_seed=wheel_pose,qualified_additional_wheel_arcs=wheel_packet,source_absence_constraint=dict(alpha_zero_only=True,maximum_distance_px=2,parts=['Wheel 0 1','Wheel 71.1439847602045 1'],boundary_samples_per_wheel=96,role='Necessary exclusion from native transparency, never positive shadow/ownership matching'),wheel_arc_observations_sha256=hashlib.sha256(arc_path.read_bytes()).hexdigest(),corrected_source_curves_sha256=hashlib.sha256(curve_path.read_bytes()).hexdigest(),superseded_point_observations_are_not_constraints=True,panel_only=args.panel_only,status='PRIVATE NECESSARY surface-interval feasibility only; visibility, curve shape and attachment not established',rim_surface_reduction=dict(original_triangles=len(frame_faces),reduced_triangles=len(rim_faces),original_area=float(full_area),reduced_area=float(coarse_area)),junction_packet_sha256=hashlib.sha256(junction_packet.read_bytes()).hexdigest(),source_model_sha256=cm['model_sha256'],aperture_observations_sha256=hashlib.sha256(ap.read_bytes()).hexdigest(),hub_observations_sha256=hashlib.sha256(hp.read_bytes()).hexdigest(),late_hub_observations_sha256=hashlib.sha256(late_path.read_bytes()).hexdigest(),rim_correction_sha256=hashlib.sha256(correction_path.read_bytes()).hexdigest(),pivot=pivot.tolist(),rows=sorted(rows,key=lambda r:r['native_frame']),complete_73_to_87=len(rows)==15 and all(r['passes_all_observed_intervals']for r in rows),limits=['Uses explicitly retraced native source centerline anchors with retained3–4px uncertainty and completed self-review. Superseded erroneous point positions are not constraints. Curve anchors are appearance samples, not persistent material vertices.','Crossbar junction packet intentionally supplies no unique junction track; none is invented.','Testing the existing common-body hypothesis is not asserting source wheels are attached rigidly to panel or canopy.','Tests a consistent physical association to the two upper model hubs through all phases; this is a geometry hypothesis, not source attachment proof. Hidden-surface visibility remains unqualified.','Only corrected phase78 left horizontal rim bounds are included; other coarse boxes remain unqualified. No source texture, complete silhouette, continuous motion or ground-support qualification.','A locally failing fit is not a global impossibility proof.','Support-edge rotation is a tested hypothesis, not source evidence of a hinge. Other support contacts, cask, occlusion, ground and full time sequence remain unqualified.','All observed uncertainty intervals remain unchanged; no geometry or published motion edited.']),indent=2)+'\n')

if __name__=='__main__':main()

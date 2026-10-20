"""Isolate wheel projection feasibility without changing approved geometry or attachment."""
import argparse, hashlib, json, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import minimize
from scipy.ndimage import distance_transform_edt, map_coordinates
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT, ROOT, load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance


def curve_distance(points, ring):
    delta = points[:, None] - ring[None]
    edges = np.roll(ring, -1, axis=0) - ring
    t = np.clip(np.sum(delta * edges[None], axis=2) / np.sum(edges * edges, axis=1)[None], 0, 1)
    return np.linalg.norm(delta - t[:, :, None] * edges[None], axis=2).min(axis=1)


def boundary(ring):
    closed = np.vstack([ring, ring[0]])
    accumulated = np.r_[0, np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))]
    samples = np.arange(96) * accumulated[-1] / 96
    return np.array([np.interp(samples, accumulated, closed[:, i]) for i in range(2)]).T


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pool', required=True)
    args = parser.parse_args()
    root = OUT / 'south-cart'
    dest = root / 'isolated-wheel-plane-diagnostic-v5'
    dest.mkdir(exist_ok=False)
    cm = json.loads((root / 'canopy-structural-cut-v4/manifest.json').read_text())
    objects = load(dict(model=str((root / 'canopy-structural-cut-v4/candidate.glb').resolve()), model_sha256=cm['model_sha256'], position=cm['position']))
    assert cm['model_sha256'] == 'a09f03ed3c25079ea22aea07988c767913c4782f11934f340dede31d044efb84'
    source = root / 'independent-observation-input-oct20-v1/native/frame-078.png'
    assert hashlib.sha256(source.read_bytes()).hexdigest() == 'ceb9ea970e5bcecefc4df120ee609ab943ac8251816042f2a1acf085e544b8ab'
    raw = Image.open(source).convert('RGBA')
    absence = distance_transform_edt(np.array(raw)[:, :, 3] == 0)
    origin = np.array([903, 690])
    hubs = next(r for r in json.loads((root / 'independent-wheel-body-observations-oct20-v1/observations.json').read_text())['frames'] if r['native_frame'] == 78)['hubs']
    arcs = next(r for r in json.loads((root / 'wheel-rim-source-audit-oct20-v1/observations.json').read_text())['frames'] if r['native_frame'] == 78)
    # Explicitly exposed upper/right/lower rim, manually inspected on native pixel grid.
    left_upper_arc = [[152,133],[156,130],[160,130],[164,130],[172,130],[176,131]]
    right_arc = [[218,147],[226,146],[234,146],[240,147],[246,150],[249,154],[250,159],[248,164],[244,167],[238,169],[232,170],[226,169],[218,166]]
    observations = dict(source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(), frame=78,
        right_arc_sprite_xy=right_arc, left_upper_arc_sprite_xy=left_upper_arc, uncertainty_px=2,
        convention='Outer exposed rim appearance, no material identities; shaft overlap excluded',
        reviewed_grid='wheel-rim-source-audit-oct20-v1/right-wheel-78-grid.png')
    (dest / 'right-arc-observations.json').write_text(json.dumps(observations, indent=2)+'\n')
    prior = json.loads((root / 'corrected-rim-wheel-arc-fit-v1/report.json').read_text())
    key = next(r for r in prior['rows'] if r['native_frame'] == 78)
    pivot = np.array(prior['pivot'])
    base_rotation = Rotation.from_quat(key['rotation'])
    canvas = Image.new('RGBA', raw.size, '#112437'); canvas.alpha_composite(raw)
    draw = ImageDraw.Draw(canvas)
    sys.path.insert(0, str(ROOT / 'level-editor/refinement'))
    import render_slots
    render_slots.acquire(directory=args.pool)
    rows = []
    ratio_functions = []
    projection_functions = []
    centers=[]
    for index, suffix in enumerate(['0 1','71.1439847602045 1']):
        _, wheel, _ = next(x for x in objects if x[0] == 'Wheel '+suffix)
        _, hub, faces = next(x for x in objects if x[0] == 'Hub '+suffix)
        wheel = np.unique(wheel, axis=0)
        center = (wheel.min(axis=0)+wheel.max(axis=0))/2
        projected_center = (base_rotation.apply(center-pivot) @ BASIS.T)[:2] + key['projected_pivot']
        points = np.vstack([np.array(arcs['points_map_xy']),np.array(left_upper_arc)+origin]) if index == 0 else np.array(right_arc)+origin
        def projected(x, vertices, center=center, projected_center=projected_center):
            return (Rotation.from_rotvec(x[:3]).apply(vertices-center) @ BASIS.T)[:,:2] + projected_center + x[3:]
        def ratios(x, projected=projected, wheel=wheel, hub=hub, faces=faces, index=index, points=points):
            uv = projected(x, wheel); ring = uv[ConvexHull(uv).vertices]
            b = boundary(ring)-origin
            values = [distance(np.array(hubs[index]['map_xy']),projected(x,hub),faces)/3]
            values.extend(curve_distance(points,ring)/2)
            if index == 0:
                values.extend(np.abs(np.array([uv[:,0].min(),uv[:,0].max()])-np.array([1053,1094]))/2)
            values.extend(map_coordinates(absence,[b[:,1],b[:,0]],order=1,mode='constant',cval=100)/2)
            return np.array(values)
        ratio_functions.append(ratios)
        projection_functions.append((projected,wheel))
        centers.append((center,projected_center))
        initial = np.r_[base_rotation.as_rotvec(),0,0]
        initial_errors = ratios(initial)
        trials=[]
        for delta in [np.zeros(3), np.array([.15,0,0]),np.array([-.15,0,0]),np.array([0,.15,0])]:
            seed=initial.copy();seed[:3]+=delta
            warm=minimize(lambda x: np.sum(np.maximum(ratios(x)-.99,0)**2),seed,method='Powell',options=dict(maxiter=80))
            for candidate in [seed,warm.x]: trials.append((float(ratios(candidate).max()),candidate))
            fit=minimize(lambda x:np.sum((x-initial)**2),warm.x,method='SLSQP',constraints=[dict(type='ineq',fun=lambda x:.999**2-ratios(x)**2)],options=dict(maxiter=150,ftol=1e-10))
            trials.append((float(ratios(fit.x).max()),fit.x))
        feasible=[t for t in trials if t[0]<=1]
        error,x=min(feasible,key=lambda t:np.sum((t[1]-initial)**2)) if feasible else min(trials,key=lambda t:t[0])
        uv=projected(x,wheel); ring=uv[ConvexHull(uv).vertices]
        draw.line([tuple(p-origin) for p in np.vstack([ring,ring[0]])],fill='#00ffff',width=1)
        for p in points-origin:draw.ellipse((p[0]-1,p[1]-1,p[0]+1,p[1]+1),fill='#ff55ff')
        plane=np.linalg.svd(wheel-center,full_matrices=False)[2][-1]
        row=dict(part='Wheel '+suffix,initial_maximum_normalized_error=float(initial_errors.max()),maximum_normalized_error=error,
            passes_necessary_intervals=error<=1,rotation=Rotation.from_rotvec(x[:3]).as_quat().tolist(),projected_center=(projected_center+x[3:]).tolist(),
            plane_normal_camera=(Rotation.from_rotvec(x[:3]).apply(plane)@BASIS.T).tolist(),rotation_change_degrees=float(np.rad2deg((Rotation.from_rotvec(x[:3])*base_rotation.inv()).magnitude())),
            projected_center_shift_px=x[3:].tolist(),errors=ratios(x).tolist())
        rows.append(row);print(row['part'],error,row['rotation_change_degrees'],flush=True)
    def joint_errors(x):
        return np.r_[ratio_functions[0](x[:5]),ratio_functions[1](np.r_[x[:3],x[5:7]])]
    joint_trials=[]
    for row in rows:
        seed=np.r_[Rotation.from_quat(row['rotation']).as_rotvec(),rows[0]['projected_center_shift_px'],rows[1]['projected_center_shift_px']]
        warm=minimize(lambda x:np.sum(np.maximum(joint_errors(x)-.99,0)**2),seed,method='Powell',options=dict(maxiter=150))
        for x in [seed,warm.x]:joint_trials.append((float(joint_errors(x).max()),x))
    error,x=min(joint_trials,key=lambda pair:pair[0])
    joint=dict(maximum_normalized_error=error,passes_necessary_intervals=error<=1,shared_rotation=Rotation.from_rotvec(x[:3]).as_quat().tolist(),independent_center_shifts=[x[3:5].tolist(),x[5:7].tolist()],limits='Shared orientation with independent projected centers; no rigid axle spacing, attachment, physical depth or contact inferred.')
    print('shared orientation independent centers',error,flush=True)
    joint_image=Image.new('RGBA',raw.size,'#112437');joint_image.alpha_composite(raw);jd=ImageDraw.Draw(joint_image)
    for i,(projected,wheel) in enumerate(projection_functions):
        uv=projected(np.r_[x[:3],x[3+2*i:5+2*i]],wheel);ring=uv[ConvexHull(uv).vertices]
        jd.line([tuple(p-origin) for p in np.vstack([ring,ring[0]])],fill='#00ffff',width=1)
    joint_image.crop((140,120,258,180)).resize((1180,600),Image.Resampling.NEAREST).save(dest/'shared-orientation-review.png')
    def rigid_errors(z):
        rotation=Rotation.from_rotvec(z[:3]);errors=[]
        for i,(center,pc) in enumerate(centers):
            projected_position=(rotation.apply(center-pivot)@BASIS.T)[:2]+key['projected_pivot']+z[3:]
            errors.extend(ratio_functions[i](np.r_[z[:3],projected_position-pc]))
        return np.array(errors)
    rigid_trials=[]
    for rot in [x[:3],base_rotation.as_rotvec()]:
        seed=np.r_[rot,0,0]
        warm=minimize(lambda z:np.sum(np.maximum(rigid_errors(z)-.99,0)**2),seed,method='Powell',options=dict(maxiter=160))
        for z in [seed,warm.x]:rigid_trials.append((float(rigid_errors(z).max()),z))
    rigid_error,z=min(rigid_trials,key=lambda pair:pair[0])
    rigid=dict(maximum_normalized_error=rigid_error,passes_necessary_intervals=rigid_error<=1,rotation=Rotation.from_rotvec(z[:3]).as_quat().tolist(),projected_pivot=(np.array(key['projected_pivot'])+z[3:]).tolist(),limits='Two-wheel rigid placement only; body/aperture, depth, support and continuous motion are untested.')
    print('rigid wheel pair',rigid_error,flush=True)
    rigid_image=Image.new('RGBA',raw.size,'#112437');rigid_image.alpha_composite(raw);rd=ImageDraw.Draw(rigid_image)
    for _,wheel in projection_functions:
        uv=(Rotation.from_rotvec(z[:3]).apply(wheel-pivot)@BASIS.T)[:,:2]+key['projected_pivot']+z[3:]-origin
        ring=uv[ConvexHull(uv).vertices];rd.line([tuple(p)for p in np.vstack([ring,ring[0]])],fill='#00ffff',width=1)
    rigid_image.crop((140,120,258,180)).resize((1180,600),Image.Resampling.NEAREST).save(dest/'rigid-pair-review.png')
    canvas.crop((140,120,258,180)).resize((1180,600),Image.Resampling.NEAREST).save(dest/'projection-review.png')
    (dest/'report.json').write_text(json.dumps(dict(status='PRIVATE projection isolation; no physical articulation or depth inferred',source_model_sha256=cm['model_sha256'],rows=rows,joint_orientation=joint,rigid_wheel_pair=rigid,
        limits=['No geometry was edited. No animation was exported.','Each wheel has an independent screen-space pose only; physical attachment, depth, contacts, and continuous trajectories are untested.','Source transparency is negative evidence only; opaque pixels do not prove wheel ownership.','Success or failure cannot alone establish articulation.','Source points retain existing uncertainties; no threshold relaxation.']),indent=2)+'\n')

if __name__ == '__main__':main()

"""Fit a consistent unchanged wheel-pair projection over qualified early source frames."""
import argparse,hashlib,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.optimize import minimize
from scipy.ndimage import distance_transform_edt,map_coordinates
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
from cart_saved_wheel_observation_audit import distance
from cart_isolated_wheel_plane_fit import curve_distance,boundary

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args();root=OUT/'south-cart';dest=root/'early-rigid-wheel-motion-diagnostic-v1';dest.mkdir(exist_ok=False)
 m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));pivot=np.array(json.loads((root/'corrected-rim-wheel-arc-fit-v1/report.json').read_text())['pivot']);seed=json.loads((root/'isolated-wheel-plane-diagnostic-v5/report.json').read_text())['rigid_wheel_pair'];previous=Rotation.from_quat(seed['rotation']);last_projection=np.array(seed['projected_pivot']);lower=json.loads((root/'wheel-rim-source-audit-oct20-v1/observations.json').read_text());extra_path=root/'early-wheel-source-arcs-v1/observations.json';extra=json.loads(extra_path.read_text());review=json.loads((extra_path.parent/'self-review.json').read_text());assert hashlib.sha256(extra_path.read_bytes()).hexdigest()==review['observations_sha256'];hubs=json.loads((root/'independent-wheel-body-observations-oct20-v1/observations.json').read_text());sources=json.loads((root/'independent-observation-input-oct20-v1/source-metadata.json').read_text());parts=[]
 for suffix in ['0 1','71.1439847602045 1']:
  _,wheel,_=next(o for o in objects if o[0]=='Wheel '+suffix);_,hub,faces=next(o for o in objects if o[0]=='Hub '+suffix);parts.append((np.unique(wheel,axis=0),hub,faces))
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots;render_slots.acquire(directory=args.pool);rows=[]
 for frame in [77,76,75]:
  source=next(r for r in sources['frames'] if r['native_frame']==frame);path=root/'independent-observation-input-oct20-v1'/source['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256'];raw=Image.open(path).convert('RGBA');absence=distance_transform_edt(np.array(raw)[:,:,3]==0);origin=np.array(source['full_map_origin']);e=next(r for r in extra['frames']if r['native_frame']==frame);l=next(r for r in lower['frames']if r['native_frame']==frame);h=next(r for r in hubs['frames']if r['native_frame']==frame)['hubs']
  def projected(x,v):return (Rotation.from_rotvec(x[:3]).apply(v-pivot)@BASIS.T)[:,:2]+x[3:]
  def errors(x):
   result=[]
   for i,(wheel,hub,faces) in enumerate(parts):
    uv=projected(x,wheel);ring=uv[ConvexHull(uv).vertices];b=boundary(ring)-origin
    result.append(distance(np.array(h[i]['map_xy']),projected(x,hub),faces)/h[i]['uncertainty_px'])
    if i==0:result.extend(curve_distance(np.array(l['points_map_xy']),ring)/l['uncertainty_px'])
    points=e['left' if i==0 else 'right']
    if points:result.extend(curve_distance(np.array(points)+origin,ring)/e['uncertainty_px'])
    result.extend(map_coordinates(absence,[b[:,1],b[:,0]],order=1,mode='constant',cval=100)/2)
   return np.array(result)
  def smooth(x):return float(np.sum((Rotation.from_rotvec(x[:3])*previous.inv()).as_rotvec()**2))
  trials=[]
  for angle in [0,.15,-.15]:
   x=np.r_[previous.as_rotvec()+[angle,0,0],last_projection];warm=minimize(lambda x:np.sum(np.maximum(errors(x)-.99,0)**2),x,method='Powell',options=dict(maxiter=100))
   fit=minimize(smooth,warm.x,method='SLSQP',constraints=[dict(type='ineq',fun=lambda x:.999**2-errors(x)**2)],options=dict(maxiter=180,ftol=1e-10))
   for y in [warm.x,fit.x]:trials.append((float(errors(y).max()),smooth(y),y))
  feasible=[t for t in trials if t[0]<=1];maximum,_,x=min(feasible,key=lambda t:t[1])if feasible else min(trials,key=lambda t:t[0]);rotation=Rotation.from_rotvec(x[:3]);row=dict(native_frame=frame,maximum_normalized_error=maximum,passes=maximum<=1,rotation=rotation.as_quat().tolist(),projected_pivot=x[3:].tolist(),orientation_step_to_next_degrees=float(np.rad2deg((rotation*previous.inv()).magnitude())));rows.append(row);print(row,flush=True)
  image=Image.new('RGBA',raw.size,'#112437');image.alpha_composite(raw);draw=ImageDraw.Draw(image)
  for wheel,hub,faces in parts:
   uv=projected(x,wheel)-origin;ring=uv[ConvexHull(uv).vertices];draw.line([tuple(p)for p in np.vstack([ring,ring[0]])],fill='#00ffff',width=1)
  image.crop((140,105,270,185)).resize((1040,640),Image.Resampling.NEAREST).save(dest/f'frame-{frame}-review.png');previous=rotation;last_projection=x[3:]
 (dest/'report.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],new_source_observations_sha256=hashlib.sha256(extra_path.read_bytes()).hexdigest(),rows=rows,limits=['Rigid two-wheel projection only; physical depth, support, chassis, panel and texture pose unqualified.','Orientation continuity is a preference, not substituted for source constraints.','No geometry or animation export; all uncertainty intervals unchanged.']),indent=2)+'\n')
if __name__=='__main__':main()

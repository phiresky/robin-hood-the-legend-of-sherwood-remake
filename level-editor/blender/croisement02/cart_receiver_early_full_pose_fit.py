"""Fit a rigid receiver with explicit uncertain wheel landmarks; no geometry changes."""
import hashlib,json
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import differential_evolution
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 root=OUT/'south-cart';manifest=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};pivot=np.array(manifest['pivot']);axis=np.array(manifest['roll_axis']);side=np.array([-axis[2],0,axis[0]]);allv=np.unique(np.concatenate([objects[n][0]for n in manifest['parts']]),axis=0);allv=allv[ConvexHull(allv).vertices];canopy=np.unique(objects['Tipped barrel canopy shell'][0],axis=0);canopy=canopy[ConvexHull(canopy).vertices];points=np.array([[1080,792],[1087,774],[1096,761],[1112,753],[1160,773],[1193,787]],float);wheel_targets=np.array([[1103,837],[1164,856]],float);wheel_names=['Wheel 0 -1','Wheel 71.1439847602045 -1'];wheels=np.array([(objects[n][0].min(0)+objects[n][0].max(0))*.5 for n in wheel_names])
 def pose(params):
  roll,yaw,pitch,x,y=params;r=Rotation.from_rotvec(np.array([0,1,0])*np.deg2rad(yaw))*Rotation.from_rotvec(side*np.deg2rad(pitch))*Rotation.from_rotvec(axis*np.deg2rad(roll));v=r.apply(allv-pivot)+pivot;lift=-v[:,1].min();t=pivot+np.array([x-pivot[0],lift,(y-(pivot[2]*SIN-pivot[1]*COS)+lift*COS)/SIN]);c=r.apply(canopy-pivot)+t;uv=np.c_[c[:,0],c[:,2]*SIN-c[:,1]*COS];h=uv[ConvexHull(uv).vertices];w=r.apply(wheels-pivot)+t;return r,t,h,np.c_[w[:,0],w[:,2]*SIN-w[:,1]*COS]
 def distances(h):
  e=np.roll(h,-1,axis=0)-h;d=points[:,None,:]-h;f=np.clip(np.einsum('nki,ki->nk',d,e)/(e*e).sum(1),0,1);return np.linalg.norm(d-f[:,:,None]*e,axis=2).min(1)
 def loss(p):
  _,_,h,w=pose(p);return float(np.mean((distances(h)/2)**2)+np.mean(((w-wheel_targets)/5)**2))
 fit=differential_evolution(loss,[(-120,-35),(-40,40),(-40,40),(1080,1170),(760,840)],seed=31,tol=1e-7,popsize=10,maxiter=180,polish=True);r,t,h,w=pose(fit.x);contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');frame=owner['frames'][64];path=LIB/frame['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==frame['sha256'];canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.open(path).convert('RGBA'),tuple(np.array(owner['display_position'])+frame['offset']));box=np.array([1040,730,1230,910]);scale=3;crop=canvas.crop(tuple(box)).resize(tuple((box[2:]-box[:2])*scale),Image.Resampling.NEAREST);sheet=Image.new('RGB',crop.size,(18,27,43));sheet.paste(crop,mask=crop.getchannel('A'));d=ImageDraw.Draw(sheet);poly=(h-box[:2])*scale;d.line([tuple(x)for x in np.r_[poly,poly[:1]]],fill=(40,255,170),width=2)
 for i,n in enumerate(wheel_names):
  q=r.apply(objects[n][0]-pivot)+t;uv=np.c_[q[:,0],q[:,2]*SIN-q[:,1]*COS];poly=(uv[ConvexHull(uv).vertices]-box[:2])*scale;d.line([tuple(x)for x in np.r_[poly,poly[:1]]],fill=(255,160,80),width=2)
 for q in np.r_[points,wheel_targets]:x,y=(q-box[:2])*scale;d.ellipse((x-3,y-3,x+3,y+3),fill=(255,80,160))
 dest=root/'receiver-early-full-pose-fit-v1';dest.mkdir(exist_ok=False);sheet.save(dest/'source-fit.png');report=dict(status='PRIVATE rigid-pose hypothesis, not an approved trajectory',native_frame=64,source_sha256=frame['sha256'],baseline_sha256=scope['family']['physical']['applied'][0]['model_sha256'],fit_parameters=fit.x.tolist(),loss=float(fit.fun),rotation=r.as_quat().tolist(),translation=t.tolist(),canopy_edge_distances=distances(h).tolist(),wheel_names=wheel_names,wheel_targets=wheel_targets.tolist(),wheel_target_uncertainty=5,canopy_landmarks=points.tolist(),canopy_uncertainty=2,wheel_centers=w.tolist(),wheel_errors=(w-wheel_targets).tolist(),limits=['Wheel centers are approximate in dark/occluded artwork, not exact observed hubs.','Full 3D orientation is fitted without scaling geometry; ground support is imposed.','Independent visible-rim, ground/contact and saved-model checks required.','Frozen terminal geometry is not assumed to be a faithful early receiver.']);(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
if __name__=='__main__':main()

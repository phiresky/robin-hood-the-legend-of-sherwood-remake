"""Fit an early receiver pose to explicitly recorded native canopy-edge landmarks.

This changes no saved model. Landmarks exclude the bright detached board and
ragged upper fragment; they describe the surviving curved canopy boundary.
"""
import json
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation
from scipy.optimize import differential_evolution
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 root=OUT/'south-cart';manifest=json.loads((root/'receiver-subframe-support-v3/manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};allv=np.concatenate([objects[n][0]for n in manifest['parts']]);canopy=objects['Tipped barrel canopy shell'][0];pivot=np.array(manifest['pivot']);axis=np.array(manifest['roll_axis']);points=np.array([[1080,792],[1087,774],[1096,761],[1112,753],[1160,773],[1193,787]],float)
 def pose(params):
  angle,x,y=params;r=Rotation.from_rotvec(axis*np.deg2rad(angle));v=r.apply(allv-pivot)+pivot;lift=-v[:,1].min();t=np.array([x-pivot[0],lift,(y-(pivot[2]*SIN-pivot[1]*COS)+lift*COS)/SIN]);c=r.apply(canopy-pivot)+pivot+t;uv=np.c_[c[:,0],c[:,2]*SIN-c[:,1]*COS];h=uv[ConvexHull(uv).vertices];return r,t,h
 def distances(h):
  a=h;b=np.roll(h,-1,axis=0);edge=b-a;delta=points[:,None,:]-a;fraction=np.clip(np.einsum('nki,ki->nk',delta,edge)/np.einsum('ki,ki->k',edge,edge),0,1);return np.linalg.norm(delta-fraction[:,:,None]*edge,axis=2).min(1)
 def loss(p):
  _,_,h=pose(p);return float(np.mean(distances(h)**2))
 fit=differential_evolution(loss,[(-100,-40),(1080,1160),(760,830)],seed=27,tol=1e-8,popsize=12,maxiter=160,polish=True);r,t,h=pose(fit.x);old=next(k for k in manifest['keys']if k['native_frame']==64);oldparams=[old['roll_degrees'],*old['screen_wheel_center']];_,_,oldh=pose(oldparams)
 contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');f=owner['frames'][64];im=Image.new('RGBA',(1792,1152));im.alpha_composite(Image.open(LIB/f['path']).convert('RGBA'),tuple(np.array(owner['display_position'])+f['offset']));box=np.array([1060,710,1230,890]);scale=3;size=tuple((box[2:]-box[:2])*scale);crop=im.crop(tuple(box)).resize(size,Image.Resampling.NEAREST);sheet=Image.new('RGB',(size[0]*3,size[1]+24),(18,27,43))
 for col,hull in enumerate([None,oldh,h]):
  img=Image.new('RGB',size,(18,27,43));img.paste(crop,mask=crop.getchannel('A'));d=ImageDraw.Draw(img)
  if hull is not None:
   poly=(hull-box[:2])*scale;d.line([tuple(p)for p in np.r_[poly,poly[:1]]],fill=(40,255,170),width=2)
  for q in (points-box[:2])*scale:d.ellipse((q[0]-3,q[1]-3,q[0]+3,q[1]+3),fill=(255,80,160))
  sheet.paste(img,(col*size[0],24));ImageDraw.Draw(sheet).text((col*size[0]+4,4),['native landmarks','old canopy projected hull','fitted canopy projected hull'][col],fill='white')
 dest=root/'receiver-early-pose-fit-v1';dest.mkdir(exist_ok=False);sheet.save(dest/'source-canopy-fit.png');report=dict(status='PRIVATE pose hypothesis; no model changed',native_frame=64,source_points=points.tolist(),receiver_sha256=manifest['model_sha256'],old_parameters=oldparams,fit_parameters=fit.x.tolist(),old_edge_rms=float(np.sqrt(loss(oldparams))),fit_edge_rms=float(np.sqrt(fit.fun)),per_landmark_distance=distances(h).tolist(),translation=(pivot+t).tolist(),rotation=r.as_quat().tolist(),limits=['Manually sampled visible canopy edge points have roughly2px uncertainty.','Only source-facing canopy edges fitted; wheel/ground/other-part occlusion and temporal continuity require independent review.','Ground support is imposed from the entire unchanged receiver, not an arbitrary hidden offset.','Projected convex hull may bridge concavity and is not an exact visibility test.'])
 (dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report),flush=True)
if __name__=='__main__':main()

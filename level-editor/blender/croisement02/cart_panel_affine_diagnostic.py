"""Diagnose whether lost panel correspondence is a rigid-fit minimum or source mismatch."""
import json,hashlib
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter,map_coordinates
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB

def main():
 folder=OUT/'south-cart/window-panel-motion-v1';fit=json.loads((folder/'fit.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');basis=np.array(fit['projection_basis']);points=np.array(fit['reference_world_points']);pivot=np.array(fit['pivot']);local=(points-pivot)@basis.T;center=pivot@basis.T;screen=local[:,:2]+center[:2];uv=screen-screen.mean(0)
 def image(frame):
  f=owner['frames'][frame];data=(LIB/f['path']).read_bytes();assert hashlib.sha256(data).hexdigest()==f['sha256'];im=np.array(Image.open(LIB/f['path']).convert('RGBA'));return gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3].astype(float)/255,np.array(owner['display_position'])+f['offset']
 ref,_,origin=image(99);coords=screen-origin;reference=map_coordinates(ref,[coords[:,1],coords[:,0]],order=1);reference=(reference-reference.mean())/reference.std();previous=next(r for r in fit['samples']if r['native_frame']==77);projected=np.array(previous['projected_points']);linear=np.linalg.lstsq(np.c_[uv,np.ones(len(uv))],projected,rcond=None)[0];initial=np.r_[linear[:2,:].T.ravel(),linear[2,:]];gray,alpha,origin=image(76)
 def project(p):return uv@p[:4].reshape(2,2).T+p[4:]
 def residual(p):
  xy=project(p)-origin;v=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);coverage=map_coordinates(alpha,[xy[:,1],xy[:,0]],order=1);return np.r_[(v-v.mean())/max(v.std(),1)-reference,(1-coverage)*3]
 fits=[]
 for dx in [-3,0,3]:
  for dy in [-12,-6,0]:
   seed=initial.copy();seed[4:]+=[dx,dy];fits.append(least_squares(residual,seed,max_nfev=150,x_scale=[.05,.05,.05,.05,3,3],diff_step=1e-4))
 best=min(fits,key=lambda r:np.sum(r.fun**2));target=project(best.x);xy=target-origin;values=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);ncc=float(np.corrcoef(values,reference)[0,1])
 def rigid_projection(p):return (local@Rotation.from_rotvec(p[:3]).as_matrix().T)[:,:2]+center[:2]+p[3:]
 seed=np.r_[previous['view_rotation_vector'],previous['screen_translation']];candidates=[]
 for dx in [-.5,0,.5]:
  for dy in [-.5,0,.5]:
   p=seed.copy();p[:2]+=[dx,dy];candidates.append(least_squares(lambda p:(rigid_projection(p)-target).ravel(),p,max_nfev=200))
 rigid=min(candidates,key=lambda r:np.sum(r.fun**2));error=float(np.sqrt(np.mean(np.sum((rigid_projection(rigid.x)-target)**2,axis=1))));dest=OUT/'south-cart/window-panel-frame76-diagnostic';dest.mkdir(exist_ok=True);report=dict(status='Diagnostic only; unconstrained affine image fit is not physical geometry',native_frame=76,source_sha256=owner['frames'][76]['sha256'],affine_ncc=ncc,affine_matrix=best.x.tolist(),rigid_reprojection_rms=error,rigid_view_rotation_vector=rigid.x[:3].tolist(),rigid_screen_translation=rigid.x[3:].tolist(),limits=['Affine shape changes are not applied to any mesh.','A good image match must still be achieved by a proper rigid pose to qualify geometry.']);(dest/'diagnostic.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
if __name__=='__main__':main()

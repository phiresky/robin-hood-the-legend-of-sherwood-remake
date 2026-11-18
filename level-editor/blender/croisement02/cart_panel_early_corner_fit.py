"""Fit observed aperture corners without scaling the frozen broken panel."""
import hashlib,json
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS
# Clockwise outer timber corners surveyed in the native pixel grid; each is uncertain by 1.5px.
CORNERS={73:[[1080,815],[1095,823],[1084,826],[1070,818]],74:[[1076,822],[1090,828],[1080,835],[1067,826]],75:[[1070,832],[1084,840],[1074,847],[1060,837]],76:[[1066,841],[1080,848],[1070,857],[1057,847]]}

def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];meshes=load(binding);vertices=np.concatenate([v for n,v,_ in meshes if n=='Physical window frame']);projected=vertices@BASIS.T;targets=np.array([[1048,872],[1059,880],[1050,893],[1034,884]],float);corners=[]
 for target in targets:
  error=np.linalg.norm(projected[:,:2]-target,axis=1);indices=np.flatnonzero(error<.001);assert len(indices)>0;index=indices[np.argmax(projected[indices,2])];corners.append(vertices[index])
 corners=np.array(corners);late=json.loads((OUT/'south-cart/window-panel-motion-v1/fit.json').read_text());pivot=np.array(late['pivot']);local=(corners-pivot)@BASIS.T;center=pivot@BASIS.T;prior=next(r for r in late['samples']if r['native_frame']==77);previous=np.r_[prior['view_rotation_vector'],prior['screen_translation']];rows=[]
 for frame in [76,75,74,73]:
  target=np.array(CORNERS[frame],float)
  def image(p):return (local@Rotation.from_rotvec(p[:3]).as_matrix().T)[:,:2]+center[:2]+p[3:]
  candidates=[]
  for tilt in [-.5,0,.5]:
   seed=previous.copy();seed[0]+=tilt;candidates.append(least_squares(lambda p:(image(p)-target).ravel(),seed,max_nfev=300))
  best=min(candidates,key=lambda f:np.sum(f.fun**2));error=np.linalg.norm(image(best.x)-target,axis=1);row=dict(native_frame=frame,observed_corners=target.tolist(),pixel_uncertainty=1.5,projected_corners=image(best.x).tolist(),rms=float(np.sqrt(np.mean(error**2))),maximum_corner_error=float(error.max()),view_rotation_vector=best.x[:3].tolist(),screen_translation=best.x[3:].tolist(),accepted=bool(error.max()<=1.5));rows.append(row);previous=best.x
 contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31')
 for row in rows:
  f=owner['frames'][row['native_frame']];assert hashlib.sha256((LIB/f['path']).read_bytes()).hexdigest()==f['sha256'];row['source_sha256']=f['sha256']
 dest=OUT/'south-cart/early-panel-corners-v1';dest.mkdir(exist_ok=True);report=dict(status='Private corner-constrained rigid pose; independent panel outline/contact review required',source_model_sha256=binding['model_sha256'],reference_world_corners=corners.tolist(),pivot=pivot.tolist(),projection_basis=BASIS.tolist(),samples=rows,limits=['Four manually surveyed aperture corners do not establish all panel boundaries.','Hidden depth is fixed provisionally and must be qualified against the receiver.','No geometry scale or deformation is used.','Frames64–72 have no observed corner fit here.']);(dest/'fit.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['native_frame'],r['rms'],r['maximum_corner_error'],r['accepted'])for r in rows])
if __name__=='__main__':main()

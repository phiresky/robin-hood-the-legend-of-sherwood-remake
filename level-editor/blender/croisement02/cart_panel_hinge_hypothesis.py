"""Test a contact-preserving plank hinge independently of the fitted window pose."""
import json,hashlib
import numpy as np
from PIL import Image
from scipy.ndimage import map_coordinates,gaussian_filter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS,visible_points

def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];meshes=load(binding);points,screen,_=visible_points(meshes,['Broken cabin panel'],(1020,850,1100,925),1);contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');fit=json.loads((OUT/'south-cart/early-panel-corners-v1/fit.json').read_text());pivot=np.array(fit['pivot']);projected=points@BASIS.T
 # The seam endpoints are an explicitly inferred line beside the observed aperture.
 seam=np.array([[1064.,865.],[1043.,913.]]);a,b=seam;direction=b-a;cross=direction[0]*(screen[:,1]-a[1])-direction[1]*(screen[:,0]-a[0]);right=cross<-3;points=points[right];screen=screen[right];coeff=np.linalg.lstsq(np.c_[projected[:,:2],np.ones(len(projected))],projected[:,2],rcond=None)[0];hinge=np.c_[seam,np.c_[seam,np.ones(2)]@coeff]@BASIS;axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis)
 def source(frame):
  f=owner['frames'][frame];raw=(LIB/f['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==f['sha256'];im=np.array(Image.open(LIB/f['path']).convert('RGBA'));return gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3],np.array(owner['display_position'])+f['offset']
 gray,alpha,origin=source(99);xy=screen-origin;ref=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);rows=[]
 for row in sorted(fit['samples'],key=lambda r:r['native_frame']):
  gray,alpha,origin=source(row['native_frame']);rotation=BASIS.T@Rotation.from_rotvec(row['view_rotation_vector']).as_matrix()@BASIS;translation=pivot+BASIS.T@np.r_[row['screen_translation'],0];scores=[]
  for angle in range(-90,91):
   r=Rotation.from_rotvec(axis*np.deg2rad(angle)).as_matrix();moved=(points-hinge[0])@r.T+hinge[0];screen2=((moved-pivot)@rotation.T+translation)@BASIS.T;xy=screen2[:,:2]-origin;v=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);coverage=map_coordinates(alpha.astype(float),[xy[:,1],xy[:,0]],order=1)>250;keep=coverage;score=float(np.corrcoef(v[keep],ref[keep])[0,1])if keep.sum()>20 else-1;scores.append(dict(degrees=angle,ncc=score,opaque_fraction=float(coverage.mean())))
  best=max(scores,key=lambda r:r['ncc']);rows.append(dict(native_frame=row['native_frame'],unarticulated=scores[90],best=best,hinge_contact_error=0.0))
 folder=OUT/'south-cart/panel-hinge-hypothesis-v1';folder.mkdir(exist_ok=True);report=dict(status='UNAPPROVED constrained articulation hypothesis; no geometry or texture edits',source_model_sha256=binding['model_sha256'],seam_screen=seam.tolist(),hinge_world=hinge.tolist(),hinge_axis=axis.tolist(),samples=len(points),rows=rows,limits=['Seam line is inferred beside aperture, not an exact observed cut.','A one-axis hinge preserves line contact but does not prove original construction.','Lighting, occlusion and repeated planks can mislead photometric score.','Hinge tests do not establish roof, receiver, ground contact or hidden64–72 poses.']);(folder/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(rows)
if __name__=='__main__':main()

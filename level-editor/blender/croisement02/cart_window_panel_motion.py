"""Fit a separate rigid window panel to late native frames, rejecting lost correspondence."""
import hashlib,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates,gaussian_filter
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS
from cart_panel_surface_points import visible_points
BASIS=np.array([[1.,0,0],[0,-COS,SIN],[0,SIN,COS]])
PARTS={'Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1'}

def main():
 adjacent='--adjacent' in sys.argv
 window_only='--window-only' in sys.argv
 receiver='--receiver' in sys.argv
 parts={'Tipped barrel canopy shell'}if receiver else PARTS-{'Broken cabin panel'}if window_only else PARTS
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];meshes=load(binding);contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31')
 points,screen,names=visible_points(meshes,parts,(1045,900,1095,935)if receiver else(1030,867,1065,899));pivot=points.mean(0);local=(points-pivot)@BASIS.T;center=pivot@BASIS.T;images={}
 for i in range(64,100):
  f=owner['frames'][i];raw=(LIB/f['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==f['sha256'];im=np.array(Image.open(LIB/f['path']).convert('RGBA'));images[i]=(gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3],np.array(owner['display_position'])+f['offset'])
 gray,alpha,origin=images[99];pos=screen-origin;reference=map_coordinates(gray,[pos[:,1],pos[:,0]],order=1);reference=(reference-reference.mean())/reference.std();fixed_reference=reference.copy();previous=np.zeros(5);rows=[]
 def projected(p):return (local@Rotation.from_rotvec(p[:3]).as_matrix().T)[:,:2]+center[:2]+p[3:]
 for frame in range(98,63,-1):
  gray,alpha,origin=images[frame]
  def sample(p):
   xy=projected(p)-origin;values=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1,mode='constant');coverage=map_coordinates(alpha.astype(float),[xy[:,1],xy[:,0]],order=1,mode='constant')/255;return values,coverage
  def residual(p):
   values,coverage=sample(p);normalized=(values-values.mean())/max(values.std(),1);return np.r_[normalized-reference,(1-coverage)*3]
  seeds=[previous.copy()]
  for direction in (-1,1):
   seed=previous.copy();seed[2]+=.07*direction;seeds.append(seed)
  fits=[least_squares(residual,seed,max_nfev=100,diff_step=1e-4,x_scale=[.05,.05,.05,2,2],bounds=([-2,-2,-2,-100,-100],[2,2,2,100,100]))for seed in seeds];best=min(fits,key=lambda fit:np.sum(fit.fun**2))
  if np.corrcoef(sample(best.x)[0],reference)[0,1]<.90:
   coarse=[]
   for dx in range(-12,13,3):
    for dy in range(-18,13,3):
     seed=previous.copy();seed[3:]+=[dx,dy];value,coverage=sample(seed)
     if coverage.mean()>=.98 and value.std()>1:coarse.append((float(np.corrcoef(value,reference)[0,1]),seed))
   for _,seed in sorted(coarse,key=lambda item:item[0],reverse=True)[:4]:fits.append(least_squares(residual,seed,max_nfev=160,diff_step=1e-4,x_scale=[.05,.05,.05,2,2],bounds=([-2,-2,-2,-100,-100],[2,2,2,100,100])))
   best=min(fits,key=lambda fit:np.sum(fit.fun**2))
   for axis in range(3):
    for sign in (-1,1):
     seed=best.x.copy();seed[axis]+=.25*sign;fits.append(least_squares(residual,seed,max_nfev=160,diff_step=1e-4,x_scale=[.05,.05,.05,2,2],bounds=([-2,-2,-2,-100,-100],[2,2,2,100,100])))
   best=min(fits,key=lambda fit:np.sum(fit.fun**2))
  p=best.x;values,coverage=sample(p);ncc=float(np.corrcoef(values,reference)[0,1]);step=float(np.linalg.norm((Rotation.from_rotvec(p[:3])*Rotation.from_rotvec(previous[:3]).inv()).as_rotvec())*180/np.pi);accepted=ncc>=(.95 if adjacent else .90) and float(coverage.mean())>=.98 and step<=18
  backward_error=None
  if adjacent and accepted:
   old_gray,old_alpha,old_origin=images[frame+1];next_reference=(values-values.mean())/max(values.std(),1)
   def reverse_residual(q):
    xy=projected(q)-old_origin;v=map_coordinates(old_gray,[xy[:,1],xy[:,0]],order=1,mode='constant');return (v-v.mean())/max(v.std(),1)-next_reference
   reverse=least_squares(reverse_residual,previous,max_nfev=100,diff_step=1e-4,x_scale=[.05,.05,.05,2,2]);backward_error=float(np.sqrt(np.mean(np.sum((projected(reverse.x)-projected(previous))**2,axis=1))));accepted=backward_error<=.5
  rows.append(dict(native_frame=frame,source_sha256=owner['frames'][frame]['sha256'],view_rotation_vector=p[:3].tolist(),screen_translation=p[3:].tolist(),ncc=ncc,fixed_endpoint_ncc=float(np.corrcoef(values,fixed_reference)[0,1]),backward_reprojection_rms=backward_error,opaque_fraction=float(coverage.mean()),step_degrees=step,accepted=accepted,jacobian_singular_values=np.linalg.svd(best.jac,compute_uv=False).tolist(),fit_seed_count=len(fits),projected_points=projected(p).tolist()))
  if not accepted:break
  previous=p
  if adjacent:reference=(values-values.mean())/max(values.std(),1)
 dest=OUT/(('south-cart/receiver-motion-adjacent-v2'if adjacent else'south-cart/receiver-motion-v1')if receiver else'south-cart/window-trim-motion-v3'if window_only else'south-cart/window-panel-motion-adjacent-v2'if adjacent else'south-cart/window-panel-motion-v1');dest.mkdir(exist_ok=True);report=dict(status='Private rigid panel correspondence; rejected frames are not extrapolated',model_sha256=binding['model_sha256'],parts=sorted(parts),pivot=pivot.tolist(),projection_basis=BASIS.tolist(),correspondence_mode='adjacent forward-backward'if adjacent else'fixed endpoint',reference_native_frame=99,reference_source_sha256=owner['frames'][99]['sha256'],reference_world_points=points.tolist(),samples=rows,limits=['Photometric correspondences can be affected by illumination, shadows and repeated boards.','A fixed view-depth pivot is inferred; screen images do not establish world depth or support contact.','This is a separate window-panel component, not a whole-cart rigid tip.','No scaling, mesh edits, new textures or early-frame motion extrapolation.','Adjacent matches can accumulate drift; compare against fixed endpoint fits in their shared reliable interval.']);(dest/'fit.json').write_text(json.dumps(report,indent=2)+'\n')
 chosen=[row for frame in [98,90,88,84,80,78,77,rows[-1]['native_frame']]for row in rows if row['native_frame']==frame];sheet=Image.new('RGB',(960,480),(18,27,43));draw=ImageDraw.Draw(sheet)
 for at,row in enumerate(chosen):
  f=owner['frames'][row['native_frame']];im=Image.open(LIB/f['path']).convert('RGBA');origin=np.array(owner['display_position'])+f['offset'];canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(origin));crop=canvas.crop((1000,830,1120,940)).resize((240,220),Image.Resampling.NEAREST);sheet.paste(crop,(at%4*240,at//4*240+20),crop);d=ImageDraw.Draw(sheet)
  for x,y in row['projected_points']:d.point(((x-1000)*2+at%4*240,(y-830)*2+at//4*240+20),fill=(40,255,140)if row['accepted']else(255,40,80))
  draw.text((at%4*240+3,at//4*240+3),f"Frame{row['native_frame']} NCC{row['ncc']:.3f}",fill='white')
 sheet.save(dest/'source-correspondence.png');print([(r['native_frame'],round(r['ncc'],3),r['accepted'])for r in rows])
if __name__=='__main__':main()

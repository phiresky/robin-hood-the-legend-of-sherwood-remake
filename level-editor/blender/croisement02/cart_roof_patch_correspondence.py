"""Track source roof regions independently before assigning rigid fragment identities."""
import hashlib,json
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter,map_coordinates
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import visible_points,BASIS

def main():
 scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['initial'][0];approach=json.loads((OUT/'south-cart/rolling-approach-ground-v3/manifest.json').read_text());translation=np.array(approach['keys'][-1]['translation']);meshes=[(n,v+translation,f)for n,v,f in load(binding)];contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');images={}
 for frame in range(60,69):
  f=owner['frames'][frame];data=(LIB/f['path']).read_bytes();assert hashlib.sha256(data).hexdigest()==f['sha256'];im=np.array(Image.open(LIB/f['path']).convert('RGBA'));images[frame]=(gaussian_filter(im[:,:,:3].mean(2),.6),im[:,:,3].astype(float)/255,np.array(owner['display_position'])+f['offset'])
 rows=[]
 for name,cx,cy in [('front',1124,763),('middle',1159,774),('rear',1196,783)]:
  points,screen,_=visible_points(meshes,{'Straw canopy shell'},(cx-10,cy-7,cx+11,cy+8));gray,alpha,origin=images[60];xy=screen-origin;known=map_coordinates(alpha,[xy[:,1],xy[:,0]],order=1)>.98;points=points[known];screen=screen[known];assert len(points)>25;pivot=points.mean(0);local=(points-pivot)@BASIS.T;center=pivot@BASIS.T;gray,alpha,origin=images[60];xy=screen-origin;reference=map_coordinates(gray,[xy[:,1],xy[:,0]],order=1);reference=(reference-reference.mean())/reference.std();previous=np.zeros(5);samples=[]
  def project(p):return (local@Rotation.from_rotvec(p[:3]).as_matrix().T)[:,:2]+center[:2]+p[3:]
  for frame in range(61,69):
   gray,alpha,origin=images[frame]
   def sample(p):
    xy=project(p)-origin;return map_coordinates(gray,[xy[:,1],xy[:,0]],order=1),map_coordinates(alpha,[xy[:,1],xy[:,0]],order=1)
   def residual(p):
    value,coverage=sample(p);return np.r_[(value-value.mean())/max(value.std(),1)-reference,3*(1-coverage)]
   coarse=[]
   for dx in [-12,-6,0,6]:
    for dy in [-6,0,6,12]:
     seed=previous.copy();seed[3:]+=[dx,dy];value,coverage=sample(seed)
     if coverage.mean()>.98 and value.std()>1:coarse.append((float(np.corrcoef(value,reference)[0,1]),seed))
   hint=previous.copy();hint[3:]+=[-6,3];seeds=[previous,hint]+[p for _,p in sorted(coarse,key=lambda x:x[0],reverse=True)[:3]];fits=[least_squares(residual,p,max_nfev=140,x_scale=[.05,.05,.05,3,3],diff_step=1e-4)for p in seeds];best=min(fits,key=lambda f:np.sum(f.fun**2));value,coverage=sample(best.x);ncc=float(np.corrcoef(value,reference)[0,1]);step=float(np.linalg.norm((Rotation.from_rotvec(best.x[:3])*Rotation.from_rotvec(previous[:3]).inv()).as_rotvec())*180/np.pi);accepted=ncc>=.92 and coverage.mean()>=.98 and step<30;samples.append(dict(native_frame=frame,source_sha256=owner['frames'][frame]['sha256'],ncc=ncc,opaque_fraction=float(coverage.mean()),step_degrees=step,accepted=bool(accepted),view_rotation_vector=best.x[:3].tolist(),screen_translation=best.x[3:].tolist(),projected_points=project(best.x).tolist()))
   if not accepted:break
   previous=best.x
  rows.append(dict(region=name,reference_world_points=points.tolist(),pivot=pivot.tolist(),samples=samples))
 dest=OUT/'south-cart/roof-region-correspondence-v1';dest.mkdir(exist_ok=True);report=dict(status='Source-region tracking only; no mesh split or rigid fragment identity implied',source_model_sha256=binding['model_sha256'],reference_native_frame=60,reference_source_sha256=owner['frames'][60]['sha256'],projection_basis=BASIS.tolist(),rows=rows,limits=['Small repeated roof regions can match ambiguously; inspect source and compare region motions before creating pieces.','Rejected correspondence is not extrapolated through breakup.','Fixed depth remains inferred; these are not support/contact fits.']);(dest/'fit.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['region'],[(s['native_frame'],round(s['ncc'],3),s['accepted'])for s in r['samples']])for r in rows])
if __name__=='__main__':main()

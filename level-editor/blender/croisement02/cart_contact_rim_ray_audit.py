"""Query exact source-facing front-rim rays, excluding irrelevant covered side faces."""
import argparse,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS

def ray_depth(point,vertices,faces):
 t=(vertices@BASIS.T)[faces];a=t[:,0,:2];b=t[:,1,:2]-a;c=t[:,2,:2]-a;d=b[:,0]*c[:,1]-b[:,1]*c[:,0];q=point-a
 u=np.divide(q[:,0]*c[:,1]-q[:,1]*c[:,0],d,out=np.zeros(len(d)),where=abs(d)>1e-12);v=np.divide(b[:,0]*q[:,1]-b[:,1]*q[:,0],d,out=np.zeros(len(d)),where=abs(d)>1e-12);keep=(abs(d)>1e-12)&(u>=0)&(v>=0)&(u+v<=1);z=t[:,0,2]+u*(t[:,1,2]-t[:,0,2])+v*(t[:,2,2]-t[:,0,2]);return float(z[keep].max(initial=-np.inf))

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args();root=OUT/'south-cart';folder=root/'corrected-contact-panel-patch-0-1-front-fit-v4';r=json.loads((folder/'report.json').read_text());pose=next(x for x in r['rows']if x['native_frame']==78);m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));v=next(v for n,v,f in objects if n=='Physical window frame');uv=v@BASIS.T;front=[]
 for xy in [[1048,872],[1059,880],[1050,893],[1034,884],[1047,875],[1056,881],[1049,889],[1038,883]]:
  ids=np.where(np.linalg.norm(uv[:,:2]-xy,axis=1)<.002)[0];front.append(v[ids[np.argmax(uv[ids,2])]])
 corners=np.array([(front[i]+front[i+4])/2 for i in range(4)]);points=np.concatenate([corners[i]*(1-np.arange(32)[:,None]/32)+corners[(i+1)%4]*(np.arange(32)[:,None]/32)for i in range(4)]);roof,faces=next((v,f)for n,v,f in objects if n=='Tipped barrel canopy shell');hinge=np.array(pose['hinge_world']);axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis);hinge_rotation=Rotation.from_rotvec(axis*pose['panel_angle_radians']);body=Rotation.from_quat(pose['rotation']);pivot=np.array(r['pivot']);translation=np.r_[pose['projected_pivot'],0]@BASIS
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release;acquire(directory=args.pool)
 try:
  rows=[]
  for label,pp,rr in [('terminal',points,roof),('held78',body.apply(hinge_rotation.apply(points-hinge[0])+hinge[0]-pivot)+translation,body.apply(roof-pivot)+translation)]:
   camera=pp@BASIS.T;depth=np.array([ray_depth(xy,rr,faces)for xy in camera[:,:2]]);hidden=depth>camera[:,2]+.001;rows.append(dict(pose=label,rays=len(points),canopy_front_rays=int(hidden.sum()),per_edge_hidden=[int(x.sum())for x in hidden.reshape(4,32)],sample_camera_xyz=camera.tolist(),hidden=hidden.tolist()))
  raw=Image.open(root/'independent-observation-input-oct20-v1/native/frame-078.png').convert('RGBA');image=Image.new('RGBA',raw.size,'#112437');image.alpha_composite(raw);draw=ImageDraw.Draw(image)
  for point,hidden in zip(rows[1]['sample_camera_xyz'],rows[1]['hidden']):
   xy=np.array(point[:2])-[903,690];draw.point(tuple(xy),fill='#ff4488'if hidden else'#00ffff')
  image.crop((130,155,180,193)).resize((1000,760),Image.Resampling.NEAREST).save(folder/'front-rim-ray-review.png');(folder/'front-rim-ray-audit.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],rows=rows,limits=['Exact projected rays from actual front-rim mid-width surface; canopy only.','These are model sample rays, not a complete native ownership mask.','Uniform depth origin preserves relative occlusion; no physical ground or cask depth inferred.']),indent=2)+'\n');print([{k:x[k]for k in ['pose','rays','canopy_front_rays','per_edge_hidden']}for x in rows],flush=True)
 finally:release()
if __name__=='__main__':main()

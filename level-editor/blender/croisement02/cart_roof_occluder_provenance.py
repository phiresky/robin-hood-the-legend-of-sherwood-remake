"""Locate held-pose rim occluders on unchanged terminal roof; not a partition mask."""
import argparse,json,sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args();root=OUT/'south-cart';fit=root/'corrected-contact-panel-patch-0-1-front-fit-v4';r=json.loads((fit/'report.json').read_text());pose=next(x for x in r['rows']if x['native_frame']==78);rays=json.loads((fit/'front-rim-ray-audit.json').read_text())['rows'][1];m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));roof,faces=next((v,f)for n,v,f in objects if n=='Tipped barrel canopy shell');body=Rotation.from_quat(pose['rotation']);pivot=np.array(r['pivot']);translation=np.r_[pose['projected_pivot'],0]@BASIS;posed=body.apply(roof-pivot)+translation;tri=(posed@BASIS.T)[faces];a=tri[:,0,:2];b=tri[:,1,:2]-a;c=tri[:,2,:2]-a;d=b[:,0]*c[:,1]-b[:,1]*c[:,0];dest=root/'roof-rim-occluder-provenance-v1';dest.mkdir(exist_ok=False)
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release;acquire(directory=args.pool)
 try:
  records=[]
  for i,point in enumerate(rays['sample_camera_xyz']):
   if not rays['hidden'][i]:continue
   q=np.array(point[:2])-a;u=np.divide(q[:,0]*c[:,1]-q[:,1]*c[:,0],d,out=np.zeros(len(d)),where=abs(d)>1e-12);v=np.divide(b[:,0]*q[:,1]-b[:,1]*q[:,0],d,out=np.zeros(len(d)),where=abs(d)>1e-12);keep=(abs(d)>1e-12)&(u>=0)&(v>=0)&(u+v<=1);depth=tri[:,0,2]+u*(tri[:,1,2]-tri[:,0,2])+v*(tri[:,2,2]-tri[:,0,2]);ids=np.where(keep)[0];j=int(ids[np.argmax(depth[ids])]);w=np.array([1-u[j]-v[j],u[j],v[j]]);terminal=w@roof[faces[j]];records.append(dict(rim_sample=i,edge=i//32,triangle=j,barycentric=w.tolist(),terminal_world=terminal.tolist(),terminal_map=(terminal@BASIS.T)[:2].tolist(),held_depth_gap=float(depth[j]-point[2])))
  raw=Image.open(root/'independent-observation-input-oct20-v1/native/frame-099.png').convert('RGBA');im=Image.new('RGBA',raw.size,'#122337');im.alpha_composite(raw);im=im.resize((raw.width*6,raw.height*6),Image.Resampling.NEAREST);draw=ImageDraw.Draw(im)
  for row in records:
   xy=(np.array(row['terminal_map'])-[953,844])*6;draw.ellipse((xy[0]-2,xy[1]-2,xy[0]+2,xy[1]+2),fill='#ff4488')
  im.save(dest/'terminal-source-occluder-points.png');report=dict(model_sha256=m['model_sha256'],records=records,unique_triangles=sorted(set(x['triangle']for x in records)),limits=['Pink points are provenance of geometry hiding a rejected posed front rim, projected into terminal source. They are NOT observed source landmarks or a proposed cut boundary.','Mapping establishes model ownership only; no source seam, physical hinge, module segmentation, or motion is proven.','No vertices, faces, approved models, or uncertainty intervals changed.']);(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(dict(samples=len(records),triangles=len(report['unique_triangles']),terminal_bounds=[np.min([x['terminal_map']for x in records],axis=0).tolist(),np.max([x['terminal_map']for x in records],axis=0).tolist()]))
 finally:release()
if __name__=='__main__':main()

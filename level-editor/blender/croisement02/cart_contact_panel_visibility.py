"""Audit relative visibility of a held joint pose without assigning physical depth."""
import argparse,hashlib,json,sys
import numpy as np
from scipy.spatial.transform import Rotation
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,ROOT,load
from cart_panel_surface_points import BASIS
import cart_panel_source_occlusion as occ

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);parser.add_argument('--folder',default='corrected-contact-panel-patch-0-1-front-fit-v4');args=parser.parse_args();root=OUT/'south-cart';folder=root/args.folder;report=json.loads((folder/'report.json').read_text());pose=next(r for r in report['rows']if r['native_frame']==78);m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));assert report['source_model_sha256']==m['model_sha256'];pivot=np.array(report['pivot']);hinge=np.array(pose.get('hinge_world',report['hinge_world']));axis=hinge[1]-hinge[0];axis/=np.linalg.norm(axis);panel_rotation=Rotation.from_rotvec(axis*pose['panel_angle_radians']);body_rotation=Rotation.from_quat(pose['rotation']);panel_names={'Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1'};transformed={}
 for name,vertices,faces in objects:
  if name in panel_names:vertices=panel_rotation.apply(vertices-hinge[0])+hinge[0]
  # Uniform camera-depth origin is a coordinate gauge: all relative depths are retained.
  camera=body_rotation.apply(vertices-pivot)@BASIS.T+np.r_[pose['projected_pivot'],0]
  transformed[name]=(camera@BASIS,faces)
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release;acquire(directory=args.pool)
 try:
  occ.BOX=np.array([1000,780,1160,970]);occ.SCALE=2;w,h=(occ.BOX[2:]-occ.BOX[:2])*occ.SCALE
  depths={n:occ.raster(v,f)for n,(v,f)in transformed.items()};body=np.maximum.reduce([z for n,z in depths.items()if n not in panel_names]);whole=np.maximum.reduce(list(depths.values()));rows=[]
  source=root/'independent-observation-input-oct20-v1/native/frame-078.png';assert hashlib.sha256(source.read_bytes()).hexdigest()=='ceb9ea970e5bcecefc4df120ee609ab943ac8251816042f2a1acf085e544b8ab';canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.open(source).convert('RGBA'),(903,690));crop=canvas.crop(tuple(occ.BOX)).resize((w,h),Image.Resampling.NEAREST);bg=Image.new('RGBA',(w,h),'#122337');bg.alpha_composite(crop);overlay=np.array(bg.convert('RGB'));hidden_all=np.zeros((h,w),bool)
  for name in sorted(panel_names):
   z=depths[name];visible=np.isfinite(z);hidden=visible&np.isfinite(body)&(body>z+.001);hidden_all|=hidden;occluders=[]
   for other,d in depths.items():
    if other in panel_names:continue
    count=int((visible&np.isfinite(d)&(d>z+.001)).sum())
    if count:occluders.append(dict(part=other,front_samples=count))
   rows.append(dict(part=name,total_projected_samples=int(visible.sum()),body_front_samples=int(hidden.sum()),occluders=occluders))
  overlay[hidden_all]=(255,90,160);mask=np.isfinite(whole);edge=mask.copy();edge[1:-1,1:-1]=mask[1:-1,1:-1]&~(mask[:-2,1:-1]&mask[2:,1:-1]&mask[1:-1,:-2]&mask[1:-1,2:]);overlay[edge]=(60,255,150);sheet=Image.new('RGB',(w*2,h+24),'#122337');sheet.paste(bg.convert('RGB'),(0,24));sheet.paste(Image.fromarray(overlay),(w,24));draw=ImageDraw.Draw(sheet);draw.text((4,4),'Native78',fill='white');draw.text((w+4,4),'Held pose outline / body covers panel in pink',fill='white');sheet.save(folder/'joint-visibility.png');result=dict(model_sha256=m['model_sha256'],fit_report_sha256=hashlib.sha256((folder/'report.json').read_bytes()).hexdigest(),rows=rows,limits=['Actual unchanged model triangles at held mathematical joint pose; no approved or saved animation.','Half-pixel source-ray sample test. Uniform depth origin has no effect on relative visibility and does not assign world placement.','No cask mesh or earlier physical cask path is included; cask visibility/contact remains unresolved.','Body front samples are geometric occlusion, not blanket evidence every obscured broad panel point must be visible in source.']);(folder/'joint-visibility.json').write_text(json.dumps(result,indent=2)+'\n');print(rows,flush=True)
 finally:release()
if __name__=='__main__':main()

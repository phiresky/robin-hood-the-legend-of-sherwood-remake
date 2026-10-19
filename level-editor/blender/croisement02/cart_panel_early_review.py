"""Inspect saved rigid panel geometry against source without refitting its edges."""
import hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS

def main():
 folder=OUT/'south-cart/window-panel-motion-early-v2';manifest=json.loads((folder/'manifest.json').read_text());model=folder/'candidate.glb';assert hashlib.sha256(model.read_bytes()).hexdigest()==manifest['model_sha256'];meshes=load(dict(model=str(model),model_sha256=manifest['model_sha256'],position=manifest['position']));scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');pivot=np.array(manifest['pivot']);box=np.array([1010,780,1130,925]);scale=3;w,h=(box[2:]-box[:2])*scale;sheet=Image.new('RGB',(int(w)*4,int(h+28)*3),(18,27,43));rows=[]
 for col,frame in enumerate([73,74,75,76]):
  key=next(k for k in manifest['keys']if k['native_frame']==frame);rot=Rotation.from_quat(key['rotation']).as_matrix();translation=np.array(key['translation']);source=owner['frames'][frame];raw=(LIB/source['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==source['sha256'];im=Image.open(LIB/source['path']).convert('RGBA');canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(np.array(owner['display_position'])+source['offset']));crop=canvas.crop(tuple(box)).resize((int(w),int(h)),Image.Resampling.NEAREST);background=Image.new('RGB',crop.size,(18,27,43));background.paste(crop,mask=crop.getchannel('A'));solid=Image.new('RGB',crop.size,(18,27,43));mask=Image.new('L',crop.size);faces=[];allpoints=[]
  for part,vertices,triangles in meshes:
   points=((vertices-pivot)@rot.T+translation)@BASIS.T;allpoints.extend(points[:,:2]);color=(155,165,180)if part=='Broken cabin panel'else(230,195,110)
   for face in triangles:faces.append((points[face,2].mean(),[tuple(p)for p in (points[face,:2]-box[:2])*scale],color))
  sd=ImageDraw.Draw(solid);md=ImageDraw.Draw(mask)
  for _,points,color in sorted(faces,key=lambda f:f[0]):sd.polygon(points,fill=color);md.polygon(points,fill=255)
  edge=np.array(mask)>np.array(mask.filter(ImageFilter.MinFilter(3)));overlay=np.array(background);overlay[edge]=(40,255,170);overlay=Image.fromarray(overlay)
  residual=next(r for r in manifest['corner_residuals']if r['native_frame']==frame)
  for row,image in enumerate([background,solid,overlay]):
   xy=(col*int(w),row*int(h+28));sheet.paste(image,(xy[0],xy[1]+28));ImageDraw.Draw(sheet).text((xy[0]+4,xy[1]+5),f"Frame {frame} / {['source','saved model solid','projected boundary'][row]} / max {residual['maximum_corner_error']:.2f}px",fill='white')
  points=np.array(allpoints);rows.append(dict(native_frame=frame,source_sha256=source['sha256'],projected_bounds=[*points.min(0),*points.max(0)],maximum_corner_error=residual['maximum_corner_error']))
 sheet.save(folder/'early-source-solid-boundary.png');report=dict(status='PRIVATE CPU projected geometry inspection; no GPU/contact approval',model_sha256=manifest['model_sha256'],rows=rows,limits=['Triangle depth sorting is a diagnostic, not a production renderer.','Boundary uses full saved model geometry, not fitted window points.','Fixed depth remains inferred and lower receiver/roof are absent.','Endpoint colors in GLB are unchanged; diagnostic solid colors identify parts.']);(folder/'early-review.json').write_text(json.dumps(report,indent=2)+'\n');print(model,rows)
if __name__=='__main__':main()

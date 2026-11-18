"""Separate a manually surveyed foreground cask from panel pose evidence."""
import hashlib,json
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates,gaussian_filter
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB,load
from cart_panel_surface_points import BASIS,visible_points

def main():
 s=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];c=json.loads((LIB/s['contract']['path']).read_text());o=next(o for o in c['native']['elements']if o['id']=='target31');fit=json.loads((OUT/'south-cart/early-panel-corners-v1/fit.json').read_text());points,screen,names=visible_points(load(s['family']['physical']['applied'][0]),['Broken cabin panel','Physical window frame','Window crossbar 0','Window crossbar 1'],(1020,850,1100,925),1);pivot=np.array(fit['pivot']);rows=[];sheet=Image.new('RGB',(1320,650),(18,27,43));box=np.array([1035,795,1145,895]);scale=3
 def source(frame):
  f=o['frames'][frame];assert hashlib.sha256((LIB/f['path']).read_bytes()).hexdigest()==f['sha256'];im=Image.open(LIB/f['path']).convert('RGBA');canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(np.array(o['display_position'])+f['offset']));return canvas,np.array(canvas)
 _,last=source(99);ref=map_coordinates(gaussian_filter(last[:,:,:3].mean(2),.6),[screen[:,1],screen[:,0]],order=1)
 for col,frame in enumerate([73,74,75,76]):
  canvas,array=source(frame);pose=next(r for r in fit['samples']if r['native_frame']==frame);projected=((points-pivot)@BASIS.T@Rotation.from_rotvec(pose['view_rotation_vector']).as_matrix().T)[:,:2]+(pivot@BASIS.T)[:2]+pose['screen_translation'];center=np.array([1114-(frame-73),815]);delta=(projected-center)/[13,16];cask=(delta**2).sum(1)<.78**2;possible=(delta**2).sum(1)<1.12**2;values=map_coordinates(gaussian_filter(array[:,:,:3].mean(2),.6),[projected[:,1],projected[:,0]],order=1);alpha=map_coordinates(array[:,:,3].astype(float),[projected[:,1],projected[:,0]],order=1)>250;ordinary=alpha&~possible
  def ncc(mask):return float(np.corrcoef(values[mask],ref[mask])[0,1])if mask.sum()>20 else None
  rows.append(dict(native_frame=frame,cask_front_center=center.tolist(),cask_front_radius=[13,16],cask_interior_samples=int(cask.sum()),uncertain_cask_boundary_samples=int((possible&~cask).sum()),other_samples=int(ordinary.sum()),all_ncc=ncc(alpha),outside_cask_ncc=ncc(ordinary),cask_interior_ncc=ncc(cask),cask_sample_alpha_fraction=float(alpha[cask].mean())if cask.any()else None))
  crop=canvas.crop(tuple(box)).resize((330,300),Image.Resampling.NEAREST);bg=Image.new('RGB',(330,300),(18,27,43));bg.paste(crop,mask=crop.getchannel('A'));sheet.paste(bg,(col*330,25));d=ImageDraw.Draw(sheet);d.text((col*330+3,3),f'{frame}: surveyed cask front',fill='white');r=np.array([13,16]);lo=(center-r-box[:2])*scale;hi=(center+r-box[:2])*scale;d.ellipse((col*330+lo[0],25+lo[1],col*330+hi[0],25+hi[1]),outline=(255,90,220),width=2);sheet.paste(bg,(col*330,350))
  for k,p in enumerate(projected):
   if k%2:continue
   x,y=(p-box[:2])*scale
   if 0<=x<330 and 0<=y<300:d.point((col*330+x,350+y),fill=(255,70,210)if cask[k]else(255,200,50)if possible[k]else(40,255,170))
  d.text((col*330+3,328),'Pink: cask core / yellow: uncertain edge',fill='white')
 dest=OUT/'south-cart/panel-cask-occlusion-v1';dest.mkdir(exist_ok=True);sheet.save(dest/'source-ownership.png');report=dict(status='Foreground ownership diagnostic, not final geometry approval',rows=rows,limits=['Cask front ellipse is manually surveyed semantic ownership, not a canonical pixel mask.','Core uses78%radius; uncertain boundary extends112%radius and is excluded separately.','Cylinder body and wheel occlusion beyond this ellipse are not classified here.','Excluding occluder does not establish remaining panel outline or physical depth.']);(dest/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(rows)
if __name__=='__main__':main()

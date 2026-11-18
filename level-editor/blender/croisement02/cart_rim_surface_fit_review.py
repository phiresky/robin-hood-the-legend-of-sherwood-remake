"""Draw diagnostic rim fits over pinned native art without changing models."""
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,load
from cart_panel_surface_points import BASIS

def main():
 root=OUT/'south-cart';folder=root/'continuous-rim-surface-hub-fit-v1';report=json.loads((folder/'report.json').read_text());m=json.loads((root/'canopy-structural-cut-v4/manifest.json').read_text());objects=load(dict(model=str((root/'canopy-structural-cut-v4/candidate.glb').resolve()),model_sha256=m['model_sha256'],position=m['position']));metadata=json.loads((root/'independent-observation-input-oct20-v1/source-metadata.json').read_text());obs=json.loads((root/'independent-observations-oct20-v1/observations.json').read_text());sheet=Image.new('RGB',(960,1440),(30,40,55));draw=ImageDraw.Draw(sheet)
 for index,frame in enumerate([75,78,83,87]):
  fit=next(r for r in report['rows']if r['native_frame']==frame);source=next(r for r in metadata['frames']if r['native_frame']==frame);points=next(r for r in obs['frames']if r['native_frame']==frame);origin=np.array(source['full_map_origin']);path=root/'independent-observation-input-oct20-v1'/source['path'];assert hashlib.sha256(path.read_bytes()).hexdigest()==source['sha256'];im=Image.open(path).convert('RGB');center=np.mean([p['map_xy']for p in points['features']],axis=0);box=np.r_[np.floor(center)-[45,35],np.floor(center)+[75,50]].astype(int);crop=im.crop(tuple(box-np.tile(origin,2))).resize((480,340),Image.Resampling.NEAREST);overlay=crop.copy();d=ImageDraw.Draw(overlay,'RGBA');rot=Rotation.from_quat(fit['rotation'])
  for name,v,f in objects:
   if name not in ['Physical window frame','Window crossbar 0','Window crossbar 1','Hub 0 1','Hub 71.1439847602045 1']:continue
   xy=(rot.apply(v-report['pivot'])@BASIS.T)[:,:2]+fit['projected_pivot'];xy=(xy-box[:2])*4
   color=(30,220,240,90)if name=='Physical window frame'else(240,80,100,110)if name.startswith('Window')else(255,210,0,70)
   for face in f:d.polygon([tuple(p)for p in xy[face]],fill=color)
  for p in points['features']:
   xy=(np.array(p['map_xy'])-box[:2])*4;r=p['uncertainty_px']*4;d.ellipse((xy[0]-r,xy[1]-r,xy[0]+r,xy[1]+r),outline=(255,255,255,255),width=1)
  y=index*360;sheet.paste(crop,(0,y+20));sheet.paste(overlay,(480,y+20));draw.text((4,y+3),f'{frame} original native artwork',fill='white');draw.text((484,y+3),'Cyan rim / red bars / yellow hubs; white observer intervals',fill='white')
 sheet.save(folder/'source-overlay.png')
if __name__=='__main__':main()

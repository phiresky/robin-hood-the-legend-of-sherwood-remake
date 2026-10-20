"""Trace only a separately visible north-cart box component; stop at mergers."""
import hashlib,json
import numpy as np
from scipy.ndimage import label
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT,LIB

def main():
 cp=LIB/'mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json';assert hashlib.sha256(cp.read_bytes()).hexdigest()=='a7caddd72232f0cb7193f3cb842ef8ffb6d638f13a04ea38d572094985a2d3aa';c=json.loads(cp.read_text());owner=next(e for e in c['native']['elements']if e['id']=='target17');previous=np.array([1437.5,339]);records=[];stop=None;dest=OUT/'north-cart/box-source-track-v1';dest.mkdir(exist_ok=False)
 for index in range(99,60,-1):
  f=owner['frames'][index];p=LIB/f['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==f['sha256'];raw=Image.open(p).convert('RGBA');pixels=np.array(raw);components,count=label(pixels[:,:,3]>0);origin=np.array(owner['display_position'])+f['offset'];candidates=[]
  for component in range(1,count+1):
   y,x=np.where(components==component)
   if not 300<=len(x)<=1700:continue
   points=np.c_[x,y]+origin;center=points.mean(0)
   if np.linalg.norm(center-previous)>35:continue
   candidates.append(dict(frame=index,source_sha256=f['sha256'],map_origin=origin.tolist(),pixel_count=len(points),centroid=center.tolist(),bounds=[*points.min(0).tolist(),*(points.max(0)+1).tolist()],points_map=points.tolist()))
  if len(candidates)!=1:stop=dict(frame=index,candidate_count=len(candidates));break
  row=candidates[0];previous=np.array(row['centroid']);records.append(row)
 selected=list(reversed(records));sheet=Image.new('RGB',(1000,((len(selected)+9)//10)*140),'#122337');draw=ImageDraw.Draw(sheet)
 for i,row in enumerate(selected):
  f=owner['frames'][row['frame']];raw=Image.open(LIB/f['path']).convert('RGBA');box=np.array(row['bounds'])-np.tile(row['map_origin'],2)+[-6,-6,6,6];crop=raw.crop(tuple(box));image=Image.new('RGBA',crop.size,'#122337');image.alpha_composite(crop);image=image.resize((image.width*2,image.height*2),Image.Resampling.NEAREST);x=i%10*100;y=i//10*140;sheet.paste(image.convert('RGB'),(x,y+20));draw.text((x+2,y+2),f'frame{row["frame"]}',fill='white')
 sheet.save(dest/'source-track.png');(dest/'observations.json').write_text(json.dumps(dict(status='Unreviewed raw-alpha component track; no physical pose',rows=selected,stopped=stop,selection=dict(component_pixels=[300,1700],max_centroid_step=35,connectivity=4,modification='none'),limits=['Terminal right-hand isolated box appearance anchors identity; every crop must be visually checked.','Component includes any contiguous painted shadow; silhouette is not automatically solid material.','No tracking through merged or ambiguous components, no hidden correspondence invented.']),indent=2)+'\n');print(dict(count=len(records),first=selected[0]['frame']if selected else None,stop=stop))
if __name__=='__main__':main()

"""Pin visible lower wheel-rim arcs without inferring occluded boundaries."""
import hashlib,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from cart_motion_glb_survey import OUT
ARCS={75:[[165,129],[170,132],[178,135],[185,136],[190,136]],76:[[157,136],[162,138],[168,141],[175,143],[182,143],[188,142],[191,140]],77:[[158,139],[164,142],[171,145],[178,146],[186,145],[192,143],[196,140]],78:[[156,143],[162,147],[170,150],[178,150],[185,148],[190,144]]}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 root=OUT/'south-cart';dest=root/'wheel-rim-source-audit-oct20-v1';dest.mkdir(exist_ok=True);src=root/'independent-observation-input-oct20-v1';metadata=json.loads((src/'source-metadata.json').read_text());rows=[];images=[]
 for n,points in ARCS.items():
  source=next(r for r in metadata['frames']if r['native_frame']==n);path=src/source['path'];assert sha(path)==source['sha256'];ring=np.array(points);box=np.r_[ring.min(0)-10,ring.max(0)+8].astype(int);size=(box[2:]-box[:2])*12;im=Image.open(path).convert('RGB').crop(tuple(box)).resize(tuple(size),Image.Resampling.NEAREST);over=im.copy();d=ImageDraw.Draw(over);xy=(ring-box[:2]+.5)*12;d.line([tuple(q)for q in xy],fill=(0,255,200),width=2)
  for q in xy:d.ellipse((q[0]-2,q[1]-2,q[0]+2,q[1]+2),fill=(0,255,200))
  sheet=Image.new('RGB',(size[0]*2,size[1]+24),(25,35,50));sheet.paste(im,(0,24));sheet.paste(over,(size[0],24));d=ImageDraw.Draw(sheet);d.text((4,4),f'{n}: pinned raw left wheel',fill='white');d.text((size[0]+4,4),'Visible lower outer-rim arc only',fill='white');sheet.save(dest/f'arc-{n}.png');images.append(sheet)
  rows.append(dict(native_frame=n,source_sha256=sha(path),source_path=str(path),full_map_origin=source['full_map_origin'],points_sprite_xy=points,points_map_xy=(ring+source['full_map_origin']).tolist(),uncertainty_px=3 if n==75 else 2,part_hypothesis='Wheel 0 1',visibility='Visible lower outer rim against darker surroundings. Upper arc, shaft crossings and axle/hub are deliberately untraced.',definition='Appearance boundary samples, not persistent wheel vertices; no exact completed ellipse or bounding box inferred.'))
 sheet=Image.new('RGB',(max(i.width for i in images),sum(i.height for i in images)),(25,35,50));y=0
 for im in images:sheet.paste(im,(0,y));y+=im.height
 sheet.save(dest/'arc-self-review.png');report=dict(status='RAW SOURCE PARTIAL WHEEL ARC TRACE; self-review required',frames=rows,recipe=dict(path=str(Path(__file__).resolve()),sha256=sha(Path(__file__))),limits=['No image/model fit used to place points; manually read pinned native pixel grids.','Only exposed lower arcs are traced; front/back wheel depth and rigid body attachment are hypotheses for testing.','No previous frozen hub observation or corrected78 horizontal extent changed.','Projected wheel silhouette distance is a necessary condition, not full texture/occlusion validation.']);(dest/'observations.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()

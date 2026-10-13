from pathlib import Path
import json,hashlib,math
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent.parent;A=B/'emb05-observed-actor-binding-v1';I=B/'emb05-native-observation-input-v1';O=B/'emb05-independent-pixel-oracle-v2';O.mkdir(exist_ok=False)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
binding=read(A/'binding.json');native=read(I/'native-v106-emb05-actors.json');level=read(I/'Croisement02.rhp.json');S=B/'runtime-static-receiver-proof-v2/browser-v1';sm=read(S/'manifest.json');sf=S/sm['rows'][0]['frames'][0]['color']['path'];background=np.array(Image.open(sf));assert sha(sf)==sm['rows'][0]['frames'][0]['color']['sha256'];masks=[]
# Independent row/run decoding, followed by the observed native bitmap digest.
for i,mask in enumerate(level['masks']):
 w,h=mask['box_size'];data=mask['mask_data'];offset=0;bitmap=np.zeros((h,w),np.uint8)
 for y in range(h):
  end=offset+1+data[offset];offset+=1;packed=[]
  while offset<end:
   control=data[offset];offset+=1;n=control&127;assert n
   if control&128:packed.extend([data[offset]]*n);offset+=1
   else:packed.extend(data[offset:offset+n]);offset+=n
  assert offset==end;bits=np.unpackbits(np.array(packed,np.uint8));bitmap[y,:min(w,len(bits))]=bits[:w]
 assert offset==len(data);assert hashlib.sha256(bitmap.tobytes()).hexdigest()==native['masks'][i]['bitmap_sha256'];masks.append(bitmap)
def actor_pixels(actor,draw_hidden):
 r=binding['resources'][actor['sprite']['png_sha256']];p=Path(r['path']);assert sha(p)==r['sha256'];rgba=np.array(Image.open(p).convert('RGBA'));rgb=rgba[:,:,:3].astype(np.uint16);packed=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);packed[rgba[:,:,3]==0]=0x7c0;assert not np.any(packed==10596);packed[packed==31]=10596;sx,sy=actor['screen_origin'];h,w=packed.shape
 for mi in actor['mask_ids']:
  mask=level['masks'][mi];mx,my=mask['box_top_left'];mw,mh=mask['box_size'];x0,y0=max(sx,mx),max(sy,my);x1,y1=min(sx+w,mx+mw),min(sy+h,my+mh)
  for y in range(y0,y1):
   for x in range(x0,x1):
    if not masks[mi][y-my,x-mx]:continue
    current=int(packed[y-sy,x-sx]);current=0x7c0 if current==10596 else current;nxt=int(packed[y-sy,x-sx+1])if x<x1-1 else 0x7c0;nxt=0x7c0 if nxt==10596 else nxt
    packed[y-sy,x-sx]=actor['outline_colors'][0]if draw_hidden and x<x1-1 and current!=nxt and (current==0x7c0 or nxt==0x7c0)else 0x7c0
 result=np.zeros((h,w,4),np.uint8);r=(packed>>11)&31;g=(packed>>5)&63;b=packed&31;result[:,:,0]=(r<<3)|(r>>2);result[:,:,1]=(g<<2)|(g>>4);result[:,:,2]=(b<<3)|(b>>2);result[:,:,3]=np.where(packed==0x7c0,0,255);result[packed==0x7c0,:3]=0;return result
rows=[];policy_path=B/'emb05-production-binding-v2/report.json';policy=read(policy_path);assert policy['status']=='PASS50_NATIVE_PIXEL_FRAMES_AND57_DEFAULT_HOST_POLICY_SAMPLES';pins={str(A/'binding.json'):sha(A/'binding.json'),str(I/'native-v106-emb05-actors.json'):sha(I/'native-v106-emb05-actors.json'),str(I/'Croisement02.rhp.json'):sha(I/'Croisement02.rhp.json'),str(sf):sha(sf)}
for s in binding['snapshots']:
 for draw_hidden in [True]:
  result=background.copy();actors=sorted((a for a in s['actors']if a['active']),key=lambda a:(float(np.float32(a['display_order'])),a['creation_serial']))
  assert all(a['map_position'][1]<1031 for a in actors)
  for a in actors:
   rgba=actor_pixels(a,draw_hidden);h,w=rgba.shape[:2];sx,sy=a['screen_origin'];sx-=594;sy-=659
   for y in range(h):
    for x in range(w):
     if not rgba[y,x,3]or not(0<=sx+x<368 and 0<=sy+y<357):continue
     if np.array_equal(rgba[y,x,:3],[41,44,33]):
      old=result[sy+y,sx+x,:3].astype(np.uint16);v=np.array([old[0]>>3,old[1]>>2,old[2]>>3]);v=(v*153)>>8;result[sy+y,sx+x,:3]=[(v[0]<<3)|(v[0]>>2),(v[1]<<2)|(v[1]>>4),(v[2]<<3)|(v[2]>>2)]
     else:result[sy+y,sx+x]=rgba[y,x]
  phase=s['source1']['sprite']['frame'];p=B/f'review-v1/native-{phase:02}.png';pins[str(p)]=sha(p);source=np.array(Image.open(p));domain=source[:,:,3]>0;result[domain]=source[domain];index=len(rows);path=O/f'case-{index:03}.png';Image.fromarray(result).save(path);rows.append({'tick':s['tick'],'phase':phase,'draw_hidden':draw_hidden,'path':path.name,'png_sha256':sha(path),'rgba_sha256':hashlib.sha256(result.tobytes()).hexdigest()})
old=read(B/'emb05-independent-pixel-oracle-v1/report.json');assert all(row['rgba_sha256']==old['rows'][2*i+1]['rgba_sha256'] for i,row in enumerate(rows));pins[str(policy_path)]=sha(policy_path)
report={'shadow_key_final_pixel_equivalence_to_raw_marker_oracle':True,'status':'INDEPENDENT57_NATIVE_DEFAULT_POLICY_ORACLES_READY','rows':rows,'pins':pins,'reference':'Original packed16 mask and byte-space blit rules, decoded source PNGs, observed native mask query order and observed actor position/creation order. Does not call editor mask preparation or composition.','limits':['Current default host policy binds drawHiddentrue, Day, shadow10596 and40percent RGB565 for observed57ticks; no custom user-toggle state asserted.','Independent native50bank RGB565 equivalence is bound by emb05-production-binding-v2/report.json.','Static Tree42/source1 and three real actors only; no blanket full-scene parity.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({'status':report['status'],'cases':len(rows)})

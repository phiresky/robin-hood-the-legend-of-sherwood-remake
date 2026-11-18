"""Adaptive source-feature hypotheses with reciprocal matching and explicit losses."""
from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image,ImageDraw
from scipy.signal import correlate2d
ROOT=Path(__file__).resolve().parents[3];B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'breakup-adaptive-landmarks-v1';O.mkdir(exist_ok=False);contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in contract['native']['elements']if e['id']=='target17');old=json.loads((B/'source-landmarks-v2.json').read_text());start=old['samples'][60]['points'];origin=np.array([1100,100]);frames=[]
for tick in range(60,100):
 f=e['frames'][tick];im=Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA');xy=np.array(e['display_position'])+f['offset']-origin;canvas=Image.new('RGBA',(420,300));canvas.alpha_composite(im,tuple(map(int,xy)));frames.append(np.array(canvas))
def match(prev,current,point,predict):
 radius=5;pad=16;x,y=map(int,np.round(point));px,py=map(int,np.round(predict));patch=prev[y-radius:y+radius+1,x-radius:x+radius+1];search=current[py-pad-radius:py+pad+radius+1,px-pad-radius:px+pad+radius+1]
 if patch.shape!=(11,11)or search.shape!=(43,43):return None
 patch=patch-patch.mean();den=float(np.sum(patch**2));sumv=correlate2d(search,np.ones((11,11)),mode='valid');sum2=correlate2d(search**2,np.ones((11,11)),mode='valid');score=correlate2d(search,patch,mode='valid')/np.sqrt(np.maximum(1e-9,den*(sum2-sumv**2/121)));iy,ix=np.unravel_index(np.argmax(score),score.shape);return np.array([px-pad+ix,py-pad+iy]),float(score[iy,ix])
grays=[f[:,:,:3].astype(float)@np.array([.2126,.7152,.0722])for f in frames];positions={p['name']:np.array(p['source_pixel'])-origin for p in start};velocity={n:np.array([4.,2.])for n in positions};alive={n:True for n in positions};rows=[];sheets={};colors=['#ff8080','#80ff80','#8080ff','#ffff80','#ff80ff','#80ffff']
for i,tick in enumerate(range(60,100)):
 row={'tick':tick,'points':[]}
 for name in positions:
  prev=positions[name].copy();score=1.;backerr=0.;ok=alive[name]
  if i and ok:
   found=match(grays[i-1],grays[i],prev,prev+velocity[name])
   if found:
    point,score=found;back=match(grays[i],grays[i-1],point,prev);backerr=float(np.linalg.norm(back[0]-prev))if back else 1e6;ok=score>=.75 and backerr<=2;positions[name]=point;velocity[name]=point-prev
   else:ok=False
   alive[name]=ok
  row['points'].append({'name':name,'source_pixel':(positions[name]+origin).tolist(),'accepted':ok,'ncc':score,'reciprocal_error':backerr})
 rows.append(row)
 if tick in[60,63,66,69,72,75,78,84,90,99]:
  im=Image.fromarray(frames[i],'RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');d=ImageDraw.Draw(im)
  for k,p in enumerate(row['points']):
   if not p['accepted']:continue
   x,y=np.array(p['source_pixel'])-origin;d.ellipse((x-3,y-3,x+3,y+3),outline=colors[k],width=1);d.text((x+4,y),p['name'],fill=colors[k])
  d.text((3,3),str(tick),fill='white');im.save(O/f'frame-{tick}.png')
(O/'report.json').write_text(json.dumps({'status':'PRIVATE_ADAPTIVE_FEATURES_REQUIRING_VISUAL_CORRESPONDENCE','records':rows,'limits':['Appearance matching can drift between repeating stripes; reciprocal check is necessary but not physical identity proof.','Lost tracks are not silently restarted.','No geometry or source timing changes.']},indent=2)+'\n')

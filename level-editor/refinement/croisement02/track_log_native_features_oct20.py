"""Track source texture features; retain uncertainty and losses at occlusion."""
from pathlib import Path
import json
import numpy as np
from scipy.ndimage import gaussian_filter, maximum_filter
from scipy.signal import correlate2d
from PIL import Image,ImageDraw
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'native-feature-tracks-oct20-v1';O.mkdir(exist_ok=True);assert not (O/'tracks.json').exists()
frames=[np.asarray(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{t:03d}.png')).astype(float)for t in range(0,88,3)]
grays=[a[:,:,:3].mean(2)for a in frames];gy,gx=np.gradient(grays[0]);a=gaussian_filter(gx*gx,1);b=gaussian_filter(gx*gy,1);c=gaussian_filter(gy*gy,1);score=a*c-b*b-.04*(a+c)**2;valid=frames[0][:,:,3]>0
score[~valid]=0;ys,xs=np.where((score==maximum_filter(score,9))&(score>np.max(score)*.002));order=np.argsort(score[ys,xs])[::-1][:180]
def match(prev,cur,x,y):
 x=int(round(x));y=int(round(y));r=4;search=8
 if not(12<=x<244 and 12<=y<225):return None
 template=prev[y-r:y+r+1,x-r:x+r+1];template=template-template.mean();norm=np.linalg.norm(template)
 if norm<20:return None
 region=cur[y-r-search:y+r+search+1,x-r-search:x+r+search+1];ones=np.ones_like(template);n=81;mean=correlate2d(region,ones,mode='valid')/n;var=correlate2d(region*region,ones,mode='valid')-n*mean**2
 corr=correlate2d(region,template,mode='valid')/(norm*np.sqrt(np.maximum(var,1e-9)));j,i=np.unravel_index(np.argmax(corr),corr.shape)
 return int(x+i-search),int(y+j-search),float(corr[j,i])
tracks=[]
for k in order:
 x,y=float(xs[k]),float(ys[k]);points=[{'tick':0,'x':x,'y':y,'confidence':1}]
 for i in range(1,30):
  m=match(grays[i-1],grays[i],x,y)
  if m is None or m[2]<.82:break
  q=match(grays[i],grays[i-1],m[0],m[1])
  if q is None or np.hypot(q[0]-x,q[1]-y)>1.5:break
  if frames[i][m[1],m[0],3]==0:break
  x,y,confidence=m;points.append({'tick':i*3,'x':x,'y':y,'confidence':confidence})
 tracks.append({'id':len(tracks),'points':points})
(O/'tracks.json').write_text(json.dumps({'status':'OBSERVATIONAL_CANDIDATES_REQUIRE_IDENTITY_REVIEW','method':'9px zero-mean normalized local correlation; 8px search per three ticks; forward-backward <=1.5px; correlation>=.82','tracks':tracks,'limitations':['Repeated grain can create false matches.','Track loss does not indicate deletion of a log.','Coordinates are source crop pixels, not a 3D trajectory.']},indent=2)+'\n')
sheet=Image.new('RGB',(256*3,237*2),(15,25,45));draw=ImageDraw.Draw(sheet)
for tile,tick in enumerate([0,15,30,45,60,87]):
 im=Image.fromarray(frames[tick//3].astype('uint8'));x0=tile%3*256;y0=tile//3*237;sheet.paste(im,(x0,y0),im)
 for tr in tracks:
  ps=[p for p in tr['points']if p['tick']<=tick]
  if len(ps)<2:continue
  color=((tr['id']*71)%160+90,(tr['id']*43)%160+90,(tr['id']*113)%160+90);draw.line([(x0+p['x'],y0+p['y'])for p in ps],fill=color,width=1)
 draw.text((x0+5,y0+5),str(tick),fill='white')
sheet.save(O/'tracks.png');print('tracks',len(tracks),'survival',[(t,sum(tr['points'][-1]['tick']>=t for tr in tracks))for t in [15,30,45,60,87]])

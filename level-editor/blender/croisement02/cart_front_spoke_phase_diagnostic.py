"""Measure source angular texture correlation without claiming unique spoke identity."""
import json,math
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import map_coordinates
ROOT=Path(__file__).resolve().parents[3];B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-spoke-phase-diagnostic-v1';O.mkdir(exist_ok=False);j=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in j['native']['elements']if e['id']=='target17');fits=json.loads((B/'wheel-breakup-edge-fit-v2/report.json').read_text())['records'];N=180;angles=np.arange(N)*2*math.pi/N;profiles=[];records=[]
for tick in range(71,100):
 f=e['frames'][tick];im=np.array(Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA'));origin=np.array(e['display_position'])+f['offset'];row=fits[tick-60];x,y,minor,angle=row['seed']if tick>=84 else row['fit'];radius=19.72279719558539;stack=[];valid=[]
 for r in np.linspace(.3,.8,12):
  xx=x+r*(radius*np.cos(angles)*math.cos(angle)-minor*np.sin(angles)*math.sin(angle))-origin[0];yy=y+r*(radius*np.cos(angles)*math.sin(angle)+minor*np.sin(angles)*math.cos(angle))-origin[1];lum=map_coordinates(im[:,:,:3].astype(float)@np.array([.2126,.7152,.0722]),[yy,xx],order=1,mode='constant');a=map_coordinates(im[:,:,3].astype(float),[yy,xx],order=1,mode='constant')>220;stack.append(lum);valid.append(a)
 stack=np.array(stack);valid=np.array(valid);profile=(stack-stack.mean(axis=1,keepdims=True)).mean(axis=0);profile/=max(1,float(profile.std()));profiles.append(profile);records.append({'tick':tick,'valid_alpha_fraction':float(valid.mean())})
ref=profiles[-1];sheet=Image.new('RGB',(1080,29*30),'#122337');dr=ImageDraw.Draw(sheet)
for i,(profile,row)in enumerate(zip(profiles,records)):
 scores=np.array([np.mean(profile*np.roll(ref,k))for k in range(N)]);peaks=sorted(range(N),key=lambda k:scores[k],reverse=True);selected=[]
 for k in peaks:
  if all(min((k-q)%N,(q-k)%N)>5 for q in selected):selected.append(k)
  if len(selected)==4:break
 row['top_phase_candidates_degrees']=[{'shift':k*2,'score':float(scores[k])}for k in selected];dr.text((1,i*30+5),str(row['tick']),fill='white')
 for k,v in enumerate(profile):
  shade=int(np.clip(128+v*45,0,255));dr.rectangle((40+k*5,i*30,44+k*5,i*30+25),fill=(shade,shade,shade))
 dr.text((950,i*30+5),str(row['top_phase_candidates_degrees'][0]['shift']),fill='cyan')
sheet.save(O/'angular-source-profiles.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_TEXTURE_CORRELATION_NOT_GEOMETRY_PHASE_PROOF','records':records,'limits':['Periodic spokes create multiple phase aliases; source RGB varies with lighting and projected surface.','Alpha validity does not establish that a sample belongs to the wheel rather than foreground canopy.','No wheel pose, geometry, material or animation changed; candidates require visual correspondence and continuous phase selection.']},indent=2)+'\n')

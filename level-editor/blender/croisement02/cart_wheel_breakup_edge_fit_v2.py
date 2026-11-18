"""Bounded fixed-radius ellipse edge fits; private diagnostic, never final motion."""
import json,math,hashlib
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from scipy.ndimage import gaussian_filter,sobel,map_coordinates
from scipy.optimize import minimize
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';OUT=BASE/'wheel-breakup-edge-fit-v2';OUT.mkdir(exist_ok=False);R=19.72279719558539;contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(x for x in contract['native']['elements']if x['id']=='target17');keys=np.array([[60,1226.1756,295,11,110],[65,1237,298,4,150],[70,1288,333,3,170],[71,1295,328,11,189],[72,1301,327,13,208],[73,1306,327,11,227],[74,1310,328,8,246],[75,1312,329,6,265],[80,1320,335,8,289],[84,1319.24618,336.15928,14.7834,313.565],[99,1319.24618,336.15928,14.7834,313.565]]);rows=[];sheets={};angles=np.linspace(0,2*math.pi,80,endpoint=False)
for tick in range(60,100):
 f=e['frames'][tick];p=ROOT/'level-editor/library'/f['path'];im=Image.open(p).convert('RGBA');origin=np.array(e['display_position'])+f['offset'];rgba=np.array(im);rgb=rgba[:,:,:3].astype(float);gray=gaussian_filter(rgb@np.array([.2126,.7152,.0722]),.6);edge=np.hypot(sobel(gray,0),sobel(gray,1));edge/=max(1,np.percentile(edge[rgba[:,:,3]>0],97));seed=np.array([np.interp(tick,keys[:,0],keys[:,j])for j in range(1,5)]);seed[3]=math.radians(seed[3])
 def ellipse(v):
  x=R*np.cos(angles);y=v[2]*np.sin(angles);a=v[3];return np.column_stack((v[0]+x*np.cos(a)-y*np.sin(a),v[1]+x*np.sin(a)+y*np.cos(a)))
 def cost(v):
  xy=ellipse(v)-origin;values=map_coordinates(edge,[xy[:,1],xy[:,0]],order=1,mode='constant',cval=0);regularizer=np.sum(((v-seed)/np.array([5,5,4,.35]))**2)*.035
  return -np.clip(values,0,2).mean()+regularizer
 bounds=[(seed[0]-6,seed[0]+6),(seed[1]-6,seed[1]+6),(max(.5,seed[2]-3),min(R,seed[2]+3)),(seed[3]-.35,seed[3]+.35)];fit=minimize(cost,seed,method='Powell',bounds=bounds,options={'maxiter':60,'xtol':.03,'ftol':.0001});row={'tick':tick,'seed':seed.tolist(),'fit':fit.x.tolist(),'objective':float(fit.fun),'optimizer_success':bool(fit.success),'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest()};rows.append(row)
 crop=(int(seed[0]-35),int(seed[1]-35),int(seed[0]+35),int(seed[1]+35));bg=Image.new('RGBA',(70,70),'#122337');bg.alpha_composite(im,(int(origin[0]-crop[0]),int(origin[1]-crop[1])));bg=bg.resize((280,280),Image.Resampling.NEAREST).convert('RGB');dr=ImageDraw.Draw(bg)
 for v,color in [(seed,'#ff82c5'),(fit.x,'#48eaff')]:
  pts=[((x-crop[0])*4,(y-crop[1])*4)for x,y in ellipse(v)];dr.line(pts+[pts[0]],fill=color,width=1)
 dr.text((4,4),f'{tick} cyan fit / pink seed',fill='white');sheet=sheets.setdefault((tick-60)//10,Image.new('RGB',(1400,560),'#122337'));j=(tick-60)%10;sheet.paste(bg,((j%5)*280,(j//5)*280))
for k,im in sheets.items():im.save(OUT/f'frames-{60+k*10}-{69+k*10}.png')
(OUT/'report.json').write_text(json.dumps({'status':'PRIVATE_EDGE_FITS_PENDING_VISUAL_REJECTION','radius_fixed':R,'records':rows,'limits':['Image edges can belong to canopy, spokes or shadows; optimizer success is not correspondence evidence.','Seed interpolation covers occluded frames only as an initial hypothesis.','No geometry, texture, animation or source timing is modified.','Both plane-normal solutions and physical contact remain unresolved.']},indent=2)+'\n')

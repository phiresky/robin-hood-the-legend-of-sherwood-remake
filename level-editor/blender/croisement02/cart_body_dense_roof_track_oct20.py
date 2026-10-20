"""Track source roof patches with reciprocal validation and retained 3D binding."""
import argparse, json, math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

p=argparse.ArgumentParser();p.add_argument('--lane',required=True,type=Path);a=p.parse_args();B=a.lane;O=B/'dense-roof-v1';O.mkdir(exist_ok=False)
lib=B/'input/level-editor/library';contract=json.loads((lib/'mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());element=next(e for e in contract['native']['elements'] if e['id']=='target17')
frames={}
for tick in range(60,100):
 f=element['frames'][tick];im=Image.open(lib/f['path']).convert('RGBA');can=Image.new('RGBA',(1600,500));can.alpha_composite(im,tuple(element['display_position'][k]+f['offset'][k] for k in range(2)));frames[tick]=np.array(can)
s=math.sin(math.radians(35));c=math.cos(math.radians(35));projection=np.array([[1,0,0],[0,-s,-c]]);ray=np.array([0,-c,s])
meta=json.loads((B/'surfaces-v2/surfaces.json').read_text());st=meta['states'][0];arr=np.load(B/'surfaces-v2/initial60.npz');vv=[];oo=[]
for i,o in enumerate(st['objects']):
 v=arr[o['key']+'_world'];f=arr[o['key']+'_triangles'];vv.append(v[f]);oo.extend([i]*len(f))
tri=np.concatenate(vv);owner=np.array(oo);xy=tri@projection.T;aa=xy[:,0];bb=xy[:,1]-aa;cc=xy[:,2]-aa;den=bb[:,0]*cc[:,1]-bb[:,1]*cc[:,0];valid=np.abs(den)>1e-8;den=np.where(valid,den,1);seeds=[]
for y in range(182,228,5):
 for x in range(1178,1260,5):
  q=np.array([x+.5,y+.5])-aa;u=(q[:,0]*cc[:,1]-q[:,1]*cc[:,0])/den;v=(bb[:,0]*q[:,1]-bb[:,1]*q[:,0])/den;hit=valid&(u>=0)&(v>=0)&(u+v<=1);ids=np.flatnonzero(hit)
  if not len(ids):continue
  points=tri[ids,0]+u[ids,None]*(tri[ids,1]-tri[ids,0])+v[ids,None]*(tri[ids,2]-tri[ids,0]);j=np.argmax(points@ray);idx=ids[j]
  if st['objects'][owner[idx]]['name']!='Surveyed closed barrel canopy' or frames[60][y,x,3]!=255:continue
  patch=frames[60][y-4:y+5,x-4:x+5,:3].astype(float)
  if patch.std()<12:continue
  seeds.append({'id':len(seeds),'pixel':[x,y],'world':points[j].tolist(),'triangle':int(idx),'trajectory':[[x,y]]})
def best(previous,current,point):
 x,y=map(int,point);half=4;radius=13;template=previous[y-half:y+half+1,x-half:x+half+1,:3].astype(float);template-=template.mean();norm=np.linalg.norm(template)
 region=current[y-half-radius:y+half+radius+1,x-half-radius:x+half+radius+1,:3].astype(float)
 patches=np.lib.stride_tricks.sliding_window_view(region,(9,9),axis=(0,1)).transpose(0,1,3,4,2).reshape(27,27,-1);patches-=patches.mean(axis=2,keepdims=True);scores=(patches@template.ravel())/(np.linalg.norm(patches,axis=2)*norm+1e-9);iy,ix=np.unravel_index(np.argmax(scores),scores.shape);return [x+int(ix)-radius,y+int(iy)-radius],float(scores[iy,ix])
records=[];last=np.zeros(5);pivot=np.mean([r['world'] for r in seeds],axis=0)
for tick in range(60,100):
 if tick>60:
  for seed in seeds:
   if len(seed['trajectory'])!=tick-60:continue
   old=seed['trajectory'][-1];new,score=best(frames[tick-1],frames[tick],old);back,rev=best(frames[tick],frames[tick-1],new);error=np.linalg.norm(np.array(back)-old)
   if score<.82 or rev<.82 or error>1.5:seed['drop']={'tick':tick,'score':score,'reverse_score':rev,'reverse_error':float(error)};continue
   seed['trajectory'].append(new)
 active=[r for r in seeds if len(r['trajectory'])==tick-59];world=np.array([r['world'] for r in active]);target=np.array([r['trajectory'][-1] for r in active])+.5
 if len(active)<4:records.append({'tick':tick,'status':'INSUFFICIENT_TRACKS','count':len(active)});continue
 def residual(p):return (((world-pivot)@Rotation.from_rotvec(p[:3]).as_matrix().T+pivot)@projection.T+p[3:]-target).ravel()
 fit=least_squares(residual,last,loss='soft_l1',f_scale=1,max_nfev=150);last=fit.x;errors=residual(last).reshape(-1,2);records.append({'tick':tick,'status':'ROOF_PATCH_FIT_NOT_MATERIAL_IDENTITY_PROOF','count':len(active),'rotation_vector':last[:3].tolist(),'screen_translation':last[3:].tolist(),'rms':float(np.sqrt(np.mean(errors**2))),'maximum_error':float(np.linalg.norm(errors,axis=1).max())})
 if tick in [60,65,66,69,72,75,78,84,99]:
  im=Image.fromarray(frames[tick]).crop((1140,160,1400,340));bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);d=ImageDraw.Draw(bg)
  for row in active:
   x,y=row['trajectory'][-1];d.ellipse((x-1142,y-162,x-1138,y-158),outline='#ff7777')
  bg.resize((780,540),Image.Resampling.NEAREST).save(O/f'tracks-{tick}.png')
(O/'report.json').write_text(json.dumps({'pivot_world':pivot.tolist(),'seeds':seeds,'records':records,'limits':['Repeated roof stripes can alias; reciprocal consistency is not independent identity proof.','Rigid roof fit is a diagnostic; cloth deformation and camera-depth require geometry review.','No model geometry or timing changed.']},indent=2)+'\n')
print([(r['tick'],r['count'],round(r.get('rms',-1),2)) for r in records])

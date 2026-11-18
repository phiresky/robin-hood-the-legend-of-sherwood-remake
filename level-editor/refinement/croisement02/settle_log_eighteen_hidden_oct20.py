"""Retain all eighteen rigid solids and settle vertically onto terrain or prior solids."""
from pathlib import Path
import sys,json,os
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
R=Path.cwd();D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(B)];from render_slots import acquire,release
from terrain_triangle_clearance import Terrain
O=D/'eighteen-terminal-hidden-settled-oct20-v1';O.mkdir(exist_ok=False);original=json.loads((D/'eighteen-terminal-hidden-seed-oct20-v1/fit.json').read_text());terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);vs=[np.array(p['vertices'])for p in original['poses']];faces=[np.array(p['triangles'])for p in original['poses']];P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]])
def directions(v):
 h=ConvexHull(v);t=v[h.simplices];e=np.concatenate([t[:,1]-t[:,0],t[:,2]-t[:,1],t[:,0]-t[:,2]]);e/=np.linalg.norm(e,axis=1)[:,None];return np.unique(np.round(h.equations[:,:3],7),axis=0),np.unique(np.round(e,7),axis=0)
ns,es=zip(*(directions(v)for v in vs));axis={}
for i in range(18):
 for j in range(i):
  c=np.cross(es[i][:,None,:],es[j][None,:,:]).reshape(-1,3);n=np.linalg.norm(c,axis=1);axis[j,i]=np.unique(np.round(np.concatenate([ns[i],ns[j],c[n>1e-8]/n[n>1e-8,None]]),7),axis=0)
def axes(i,j):return axis[min(i,j),max(i,j)]
def contact_shift(i,j,placed):
 a=axes(i,j);x=vs[i]@a.T;y=placed[j]@a.T;lo=y.min(0)-x.max(0);hi=y.max(0)-x.min(0);speed=a[:,1];still=abs(speed)<1e-8
 if np.any((lo[still]>1e-7)|(hi[still]<-1e-7)):return None
 lo=lo[~still]/speed[~still];hi=hi[~still]/speed[~still];start=np.minimum(lo,hi).max();end=np.maximum(lo,hi).min();return float(end) if start<=end else None
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 placed={};supports={};shifts={}
 for i in sorted(range(18),key=lambda i:vs[i][:,1].min()):
  height=-terrain.clearance(vs[i],faces[i])+.001;support='terrain'
  for j in placed:
   s=contact_shift(i,j,placed)
   if s is not None and s+.001>height:height=s+.001;support=j
  placed[i]=vs[i]+[0,height,0];supports[i]=support;shifts[i]=height
 poses=[]
 for i,p in enumerate(original['poses']):poses.append(dict(p,vertices=placed[i].tolist(),center=(np.array(p['center'])+[0,shifts[i],0]).tolist(),settling_shift=shifts[i],support=supports[i]))
 gaps=[]
 for i in range(18):
  for j in range(i):
   a=axes(i,j);x=placed[i]@a.T;y=placed[j]@a.T;gaps.append(float(np.maximum(x.min(0)-y.max(0),y.min(0)-x.max(0)).max()))
 source=D.parent/'state-target-evidence/log-trap/full-motion/087.png';im=Image.open(source).convert('RGBA');src=np.array(im)[:,:,3]>0;oc=Image.new('L',im.size);oc.paste(Image.open(D.parent/'baseline/masks/000030.png'),(-70,90));occ=np.asarray(oc)>0;ms=[]
 for v in placed.values():
  xy=v@P.T-[390,441];h=ConvexHull(xy);m=Image.new('1',im.size);ImageDraw.Draw(m).polygon([tuple(x)for x in xy[h.vertices]],fill=1);ms.append(np.asarray(m,bool))
 union=np.any(ms,axis=0);a=np.array(im);a[union&~src]=[255,70,170,255];a[src&~union]=[20,230,255,255];Image.fromarray(a).save(O/'source-comparison.png');bank=[terrain.clearance(placed[i],faces[i])for i in range(18)];result={'status':'PRIVATE_SUPPORTED_18_RIGID_ENDPOINT_SOURCE_REVIEW_REQUIRED','poses':poses,'minimum_pair_gap':min(gaps),'bank_clearances':bank,'source_missing':int((src&~union).sum()),'source_extra':int((union&~src).sum()),'source_extra_outside_tree_mask':int((union&~src&~occ).sum()),'limits':['Every body rests on terrain or an already settled body; contact is geometric, not a center-of-mass stability certificate.','Original eighteen solids and identity retained; no source pixels edited.','Large source displacement must be corrected before review. No trajectory certificate.']};(O/'fit.json').write_text(json.dumps(result,indent=2)+'\n');print({k:v for k,v in result.items()if k not in ['poses','limits']},flush=True)
finally:release()

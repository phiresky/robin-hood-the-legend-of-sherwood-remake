"""Track source appearance inside hypothesized visible rigid log surfaces.

Z-buffer ownership comes from the pending endpoint model, not an authoritative
native body segmentation. Translation matches are diagnostics, never adoption.
"""
from pathlib import Path
import json
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion
ROOT=Path(__file__).resolve().parents[3]
D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
B=D.parent/'physical-trap-motion-oct13-v1'
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies']
motion=json.loads((D/'source-motion-full-roll-v7/motion.json').read_text())
s,c=np.sin(np.deg2rad(35)),np.cos(np.deg2rad(35))
P=np.array([[1,0,0],[0,-c,s]]);ray=np.array([0,s,c])
images=[np.asarray(Image.open(D.parent/f'state-target-evidence/log-trap/full-motion/{t:03}.png').convert('RGBA')) for t in (0,3)]
h,w=images[0].shape[:2];depth=np.full((h,w),-np.inf);owner=np.full((h,w),-1)
for k,(body,pose) in enumerate(zip(base,motion['samples'][0]['poses'])):
 vertices=(np.array(body['vertices'])-body['center'])@np.array(pose['rotation']).T+pose['center'];xy=vertices@P.T-[390,441];z=vertices@ray
 for ids in body['triangles']:
  tri=xy[ids];lo=np.maximum(np.floor(tri.min(0)).astype(int),0);hi=np.minimum(np.ceil(tri.max(0)).astype(int),[w-1,h-1])
  if np.any(hi<lo):continue
  m=np.vstack([tri.T,np.ones(3)])
  if abs(np.linalg.det(m))<1e-8:continue
  yy,xx=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1];weights=np.linalg.solve(m,np.array([xx.ravel()+.5,yy.ravel()+.5,np.ones(xx.size)]));zz=z[ids]@weights;inside=(weights.min(0)>=-1e-8)&(zz>depth[yy,xx].ravel());ys=yy.ravel()[inside];xs=xx.ravel()[inside];depth[ys,xs]=zz[inside];owner[ys,xs]=k
trace=json.loads((D/'source-cap-correspondence-input-oct20-v1/source-trace.json').read_text())
cap_owners=[]
for obs in trace['observations']:
 x,y=obs['source_image_xy'];patch=owner[max(0,y-2):min(h,y+3),max(0,x-2):min(w,x+3)];ids,counts=np.unique(patch,return_counts=True);cap_owners.append({'cap':obs['id'],'center_owner':int(owner[y,x]),'nearby_owner_pixels':{str(k):int(n)for k,n in zip(ids,counts)}})
rows=[]
for k in range(10):
 mask=binary_erosion((owner==k)&(images[0][:,:,3]>0),iterations=2);ys,xs=np.where(mask);valid=(xs>=12)&(xs<w-12)&(ys>=12)&(ys<h-12);ys,xs=ys[valid],xs[valid]
 if len(xs)<20:rows.append({'body':k,'pixels':len(xs),'matches':[]});continue
 a=images[0][ys,xs,:3].astype(float);a-=a.mean(0);matches=[]
 for dy in range(-12,13):
  for dx in range(-12,13):
   known=images[1][ys+dy,xs+dx,3]>0
   if known.mean()<.95:continue
   aa=a[known];bb=images[1][ys[known]+dy,xs[known]+dx,:3].astype(float);aa=aa-aa.mean(0);bb-=bb.mean(0);den=np.linalg.norm(aa)*np.linalg.norm(bb)
   if den>0:matches.append({'shift':[dx,dy],'ncc':float((aa*bb).sum()/den),'retained_fraction':float(known.mean())})
 matches.sort(key=lambda row:-row['ncc']);prior=(np.array(motion['samples'][1]['poses'][k]['center'])-motion['samples'][0]['poses'][k]['center'])@P.T
 rows.append({'body':k,'pixels':len(xs),'inherited_center_shift':prior.tolist(),'matches':matches[:5]})
out=D/'source-correspondence-diagnosis-v1/visible-body-translation.json';out.write_text(json.dumps({'status':'HYPOTHESIZED_MODEL_OWNERSHIP_SOURCE_APPEARANCE_DIAGNOSTIC','limits':['Pending endpoint geometry determines segmentation.','Rotating bark and occlusion violate pure translation; no automatic motion adoption.'],'rows':rows,'cap_hypothesized_ownership':cap_owners},indent=2)+'\n');print(json.dumps(cap_owners))

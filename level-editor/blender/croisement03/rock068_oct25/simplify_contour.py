"""Remove raster direction steps only when every native pixel center keeps exact ownership."""
from pathlib import Path
import json,numpy as np
from matplotlib.path import Path as Poly
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'vector-simple-v11';O.mkdir(exist_ok=True);data=json.loads((D/'vector-quality-v10/contours.json').read_text());reports=[]
def inside(poly,pts):return Poly(np.vstack([poly,poly[0]])).contains_points(pts)
def crossing(a,b,c,d):
 def cross(u,v):return u[0]*v[1]-u[1]*v[0]
 p=cross(b-a,c-a);q=cross(b-a,d-a);r=cross(d-c,a-c);s=cross(d-c,b-c)
 return p*q< -1e-10 and r*s< -1e-10
for name,row in data.items():
 loops=[]
 for raw in row['loops']:
  original=np.array(raw);p=original.copy();removed=0
  for iteration in range(1000):
   candidates=[]
   for i,b in enumerate(p):
    a=p[i-1];c=p[(i+1)%len(p)];u=c-a
    if u@u<1e-9:continue
    foot=a+np.clip((b-a)@u/(u@u),0,1)*u;dist=np.linalg.norm(b-foot)
    if dist<=1.0:candidates.append((dist,i))
   accepted=False
   for dist,i in sorted(candidates):
    a=p[i-1];b=p[i];c=p[(i+1)%len(p)];new=np.delete(p,i,0)
    if any(crossing(a,c,d,e) for j,(d,e) in enumerate(zip(p,np.roll(p,-1,axis=0))) if j not in [(i-1)%len(p),i]):continue
    bounds=np.array([a,b,c]);lo=np.floor(bounds.min(0)).astype(int)-1;hi=np.ceil(bounds.max(0)).astype(int)+1;x,y=np.meshgrid(np.arange(lo[0],hi[0])+ .5,np.arange(lo[1],hi[1])+.5);pts=np.c_[x.ravel(),y.ravel()]
    if np.array_equal(inside(p,pts),inside(new,pts)):
     p=new;removed+=1;accepted=True;break
   if not accepted:break
  lo=np.floor(original.min(0)).astype(int)-1;hi=np.ceil(original.max(0)).astype(int)+1;x,y=np.meshgrid(np.arange(lo[0],hi[0])+.5,np.arange(lo[1],hi[1])+.5);pts=np.c_[x.ravel(),y.ravel()];assert np.array_equal(inside(original,pts),inside(p,pts))
  reports.append({'name':name,'before':len(original),'after':len(p),'removed':removed,'pixel_center_changes':0});loops.append(p.tolist())
 row['loops']=loops
(O/'contours.json').write_text(json.dumps(data,indent=2)+'\n');(O/'simplification.json').write_text(json.dumps({'status':'EXACT_PIXEL_CENTER_COVERAGE_RETAINED','contours':reports},indent=2)+'\n');print(reports)

"""Triangulate a union domain with interior material boundaries as recovered constraints."""
import numpy as np
from scipy.spatial import Delaunay
from matplotlib.path import Path as Poly

def triangulate(domain,interior):
 points=[];segments=[];lookup={}
 def add(p):
  key=tuple(np.round(p,8))
  if key not in lookup:lookup[key]=len(points);points.append(list(p))
  return lookup[key]
 for loop in [*domain,*interior]:
  ids=[]
  for a,b in zip(loop,np.roll(loop,-1,axis=0)):
   count=max(1,int(np.ceil(np.linalg.norm(b-a)/1.5)));ids.extend(add(a+(b-a)*i/count) for i in range(count))
  segments.extend((a,b) for a,b in zip(ids,np.roll(ids,-1)) if a!=b)
 pts=np.array(points);lo=np.floor(pts.min(0));hi=np.ceil(pts.max(0));x,y=np.meshgrid(np.arange(lo[0]+.5,hi[0],1),np.arange(lo[1]+.5,hi[1],1));grid=np.c_[x.ravel(),y.ravel()];inside=np.zeros(len(grid),bool)
 for loop in domain:inside^=Poly(loop).contains_points(grid)
 for p in grid[inside]:add(p)
 # Split crossing constraints before Delaunay edge recovery.
 pts=np.array(points)
 for i,(a,b) in enumerate(segments):
  va=pts[b]-pts[a]
  for c,d in segments[i+1:]:
   vb=pts[d]-pts[c];den=va[0]*vb[1]-va[1]*vb[0]
   if abs(den)<1e-10:continue
   q=pts[c]-pts[a];ta=(q[0]*vb[1]-q[1]*vb[0])/den;tb=(q[0]*va[1]-q[1]*va[0])/den
   if 1e-8<ta<1-1e-8 and 1e-8<tb<1-1e-8:add(pts[a]+ta*va)
 # Split at existing collinear vertices before recovering edges.
 pts=np.array(points);split=[]
 for a,b in segments:
  v=pts[b]-pts[a];t=(pts-pts[a])@v/(v@v);dist=np.linalg.norm(pts-pts[a]-t[:,None]*v,axis=1);ids=np.where((t>=-1e-8)&(t<=1+1e-8)&(dist<1e-7))[0];ids=ids[np.argsort(t[ids])];split.extend((int(i),int(j)) for i,j in zip(ids[:-1],ids[1:]) if i!=j)
 segments=list({tuple(sorted(s)) for s in split})
 for it in range(20):
  pts=np.array(points);f=Delaunay(pts).simplices;edges={tuple(sorted((int(a),int(b)))) for t in f for a,b in zip(t,np.roll(t,-1))};missing=[s for s in segments if s not in edges]
  if not missing:break
  replacements={}
  for a,b in missing:
   i=add((pts[a]+pts[b])/2);assert i not in [a,b];replacements[(a,b)]=[(a,i),(i,b)]
  segments=[tuple(sorted(v)) for s in segments for v in replacements.get(s,[s])]
 else:raise RuntimeError('Unrecovered constraints')
 centers=pts[f].mean(1);inside=np.zeros(len(f),bool)
 for loop in domain:inside^=Poly(loop).contains_points(centers)
 f=f[inside];v=pts[f];area=(v[:,1,0]-v[:,0,0])*(v[:,2,1]-v[:,0,1])-(v[:,1,1]-v[:,0,1])*(v[:,2,0]-v[:,0,0]);return pts,f[abs(area)>1e-9]

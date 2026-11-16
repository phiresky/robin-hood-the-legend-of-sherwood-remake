"""Recover continuous contour constraints in a well-spaced interior Delaunay mesh."""
import numpy as np
from scipy.spatial import Delaunay
from matplotlib.path import Path as Poly

def triangulate(loops):
 sampled=[]
 for loop in loops:
  q=[]
  for a,b in zip(loop,np.roll(loop,-1,axis=0)):
   count=max(1,int(np.ceil(np.linalg.norm(b-a)/1.5)));q.extend((a+(b-a)*i/count).tolist() for i in range(count))
  sampled.append(np.array(q))
 points=[];segments=[]
 for loop in sampled:
  start=len(points);points.extend(loop.tolist());segments.extend((start+i,start+(i+1)%len(loop)) for i in range(len(loop)))
 pts=np.array(points);lo=np.floor(pts.min(0));hi=np.ceil(pts.max(0));x,y=np.meshgrid(np.arange(lo[0]+1,hi[0],2),np.arange(lo[1]+1,hi[1],2));grid=np.c_[x.ravel(),y.ravel()];inside=np.zeros(len(grid),bool)
 for loop in sampled:inside^=Poly(loop).contains_points(grid)
 grid=grid[inside];distance=np.full(len(grid),np.inf)
 for a,b in segments:
  u=pts[b]-pts[a];t=np.clip((grid-pts[a])@u/(u@u),0,1);distance=np.minimum(distance,np.linalg.norm(grid-(pts[a]+t[:,None]*u),axis=1))
 points.extend(grid[distance>.5].tolist())
 for iteration in range(14):
  pts=np.array(points);tri=Delaunay(pts);edges={tuple(sorted((int(a),int(b)))) for f in tri.simplices for a,b in [(f[0],f[1]),(f[1],f[2]),(f[2],f[0])]};missing=[(a,b) for a,b in segments if tuple(sorted((a,b))) not in edges]
  if not missing:break
  known={tuple(np.round(p,9)):i for i,p in enumerate(points)};replacement={}
  for a,b in missing:
   mid=(pts[a]+pts[b])/2;key=tuple(np.round(mid,9));i=known.get(key)
   if i is None:i=len(points);points.append(mid.tolist());known[key]=i
   replacement[(a,b)]=[(a,i),(i,b)]
  segments=[e for edge in segments for e in replacement.get(edge,[edge])]
 else:raise RuntimeError('Boundary constraints not recovered')
 centers=pts[tri.simplices].mean(1);inside=np.zeros(len(centers),bool)
 for loop in sampled:inside^=Poly(loop).contains_points(centers)
 f=tri.simplices[inside];p=pts[f];u=p[:,1]-p[:,0];v=p[:,2]-p[:,0];f=f[np.abs(u[:,0]*v[:,1]-u[:,1]*v[:,0])>1e-8];p=pts[f];lens=np.stack([np.linalg.norm(p[:,0]-p[:,1],axis=1),np.linalg.norm(p[:,1]-p[:,2],axis=1),np.linalg.norm(p[:,2]-p[:,0],axis=1)],axis=1);angles=[]
 for k in range(3):
  a=lens[:,k];b=lens[:,(k+1)%3];c=lens[:,(k+2)%3];angles.append(np.degrees(np.arccos(np.clip((b*b+c*c-a*a)/(2*b*c),-1,1))))
 angle=np.min(angles,axis=0);return pts,f,{'recovery_iterations':iteration,'minimum_angle_degrees':float(angle.min()),'angle_percentiles':np.percentile(angle,[1,5,50]).tolist(),'boundary_segments':len(segments)}

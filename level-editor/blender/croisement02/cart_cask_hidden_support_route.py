import sys,json,heapq,math
import numpy as np
from scipy.ndimage import distance_transform_edt

from cart_cask_tree_rays import *
c=json.loads((BASE/'context.json').read_text());parts=[p for a in c['assets']for p in primitives(a)];m=json.loads((OUT/'south-cart/hidden-support-proposal-v1/manifest.json').read_text());start=np.array(m['support_start']);end=np.array(m['inferred_anchor']);lo=np.array([1173,561]);shape=(35,37);mask=np.zeros(shape,bool)
for iy in range(shape[0]):
 for ix in range(shape[1]):
  x,y=lo+[ix,iy];world=np.array([x,(end[2]*SIN-y)/COS,end[2]]);found=hits(parts,[x,y]);mask[iy,ix]=any(h['camera_depth']>world@[0,SIN,COS]+1.3 for h in found)
distance=distance_transform_edt(mask);allowed=distance>=2;scr=lambda w:np.array([w[0],w[2]*SIN-w[1]*COS]);s=tuple(np.rint(scr(start)-lo).astype(int)[::-1]);t=tuple(np.rint(scr(end)-lo).astype(int)[::-1]);allowed[s]=True;allowed[t]=True;queue=[(0,s)];cost={s:0};parent={}
while queue:
 d,u=heapq.heappop(queue)
 if d>cost[u]:continue
 if u==t:break
 for dy,dx in [(-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)]:
  v=(u[0]+dy,u[1]+dx)
  if not(0<=v[0]<shape[0]and 0<=v[1]<shape[1]and allowed[v]):continue
  nd=d+math.hypot(dx,dy)
  if nd<cost.get(v,1e9):cost[v]=nd;parent[v]=u;heapq.heappush(queue,(nd,v))
assert t in cost,'No safely covered route';path=[t]
while path[-1]!=s:path.append(parent[path[-1]])
path=list(reversed(path));points=[(lo+np.array(p[::-1])).tolist()for p in path];points[0]=scr(start).tolist();points[-1]=scr(end).tolist();out={'status':'Inferred support centerline route behind retained canopy; finite surface audit pending','screen_points':points,'constant_world_z':float(end[2]),'screen_length':cost[t],'minimum_grid_coverage_clearance':float(min(distance[p]for p in path[1:-1])),'straight_span':float(np.linalg.norm(scr(start)-scr(end)))};(OUT/'south-cart/cask-tree-ray-audit-v1/hidden-support-route.json').write_text(json.dumps(out,indent=2)+'\n');print(out)

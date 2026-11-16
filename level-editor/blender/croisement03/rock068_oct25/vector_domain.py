"""Continuous source-domain outlines checked at every native sample center."""
from pathlib import Path
import json, numpy as np, contourpy
from matplotlib.path import Path as PolyPath
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'vector-domain-v9';O.mkdir(exist_ok=True)
z=np.load(B/'rocks-completion-oct24-v1/candidates/group-068-v3/domains.npz');output={}
for name in ['building-068','building-069']:
 mask=z[name+'__R'];yy,xx=np.indices(mask.shape);points=np.c_[xx.ravel()+.5,yy.ravel()+.5]
 loops=contourpy.contour_generator(x=np.arange(mask.shape[1])+.5,y=np.arange(mask.shape[0])+.5,z=mask.astype(float)).lines(.5)
 cleaned=[]
 for loop in loops:
  p=loop[:-1];keep=[]
  for i,b in enumerate(p):
   a=p[i-1];c=p[(i+1)%len(p)];u=b-a;v=c-b
   if abs(u[0]*v[1]-u[1]*v[0])>1e-8:keep.append(b)
  cleaned.append(np.array(keep))
 inside=np.zeros(mask.size,bool)
 for loop in cleaned:inside ^= PolyPath(np.vstack([loop,loop[0]])).contains_points(points)
 changed=np.flatnonzero(inside!=mask.ravel());assert len(changed)==0,(name,len(changed))
 output[name]={'loops':[p.tolist() for p in cleaned],'original_contour_vertices':sum(len(p)-1 for p in loops),'continuous_vertices':sum(len(p) for p in cleaned),'coverage_changed_pixels':int(len(changed)),'body_pixels':int(mask.sum())}
(O/'contours.json').write_text(json.dumps(output,indent=2)+'\n');print({k:{a:b for a,b in v.items() if a!='loops'} for k,v in output.items()})

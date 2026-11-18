"""Measure solid blunt-end alternatives without changing the frozen pile."""
from pathlib import Path
import json,numpy as np
from scipy.spatial import ConvexHull
from PIL import Image
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
f=json.loads((D/'source-j-shaft-corrected-v40/fit.json').read_text());q=json.loads((D/'source-finite-left-separated-v38/probe.json').read_text());axis=np.array(q['axis']);center=np.array(q['center']);P=np.array([[1,0,0],[0,-np.cos(np.deg2rad(35)),np.sin(np.deg2rad(35))]])
known=np.array(Image.open(D/'static-ready-source-oct20-v1/static-ready-crop.png'))[:,:,3]>0;xx,yy=np.meshgrid(np.arange(known.shape[1])+390.5,np.arange(known.shape[0])+441.5);points=np.c_[xx.ravel(),yy.ravel()]
def coverage(bodies):
 m=np.zeros(len(points),bool)
 for b in bodies:
  xy=np.array(b)@P.T;eq=ConvexHull(xy).equations;sel=np.flatnonzero(np.all((points>=xy.min(0))&(points<=xy.max(0)),axis=1));m[sel]|=np.all(points[sel]@eq[:,:2].T+eq[:,2]<=1e-8,axis=1)
 return m.reshape(known.shape)
def clip(v,n,t):
 h=ConvexHull(v);edges=np.unique(np.sort(np.concatenate([h.simplices[:,[0,1]],h.simplices[:,[1,2]],h.simplices[:,[2,0]]]),axis=1),axis=0);dist=(v-center)@n-t;aa,bb=edges.T;hit=dist[aa]*dist[bb]<0;aa,bb=aa[hit],bb[hit];r=dist[aa]/(dist[aa]-dist[bb]);z=np.r_[v[dist<=1e-9],v[aa]+r[:,None]*(v[bb]-v[aa])];return z[ConvexHull(z).vertices]
rows=[]
for tip in [8,12,16,20]:
 v=clip(np.array(f['custom_vertices'][15]),axis,tip);bodies=list(f['custom_vertices']);bodies[15]=v;mask=coverage(bodies);row={'tip':tip,'missing':int((known&~mask).sum()),'extra':int((~known&mask).sum()),'vertices':v.tolist()};rows.append(row)
out=D/'source-blunt-left-probes-v43';out.mkdir(exist_ok=True);(out/'probes.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps([{k:r[k]for k in ['tip','missing','extra']}for r in rows],indent=2))

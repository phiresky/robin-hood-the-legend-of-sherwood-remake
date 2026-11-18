"""Exact convex SAT overlap audit for a frozen endpoint candidate."""
from pathlib import Path
import sys,json,hashlib
import numpy as np
from scipy.spatial import ConvexHull
p=Path(sys.argv[1]);m=json.loads(p.read_text());verts=[np.array(q['vertices'])for q in m['poses']];ns=[];es=[]
for v in verts:
 h=ConvexHull(v);t=v[h.simplices];e=np.concatenate([t[:,1]-t[:,0],t[:,2]-t[:,1],t[:,0]-t[:,2]]);e/=np.linalg.norm(e,axis=1)[:,None];es.append(np.unique(np.round(e,8),axis=0));ns.append(h.equations[:,:3])
rows=[]
for i in range(len(verts)):
 for j in range(i):
  c=np.cross(es[i][:,None,:],es[j][None,:,:]).reshape(-1,3);length=np.linalg.norm(c,axis=1);c=c[length>1e-9]/length[length>1e-9,None];axes=np.concatenate([ns[i],ns[j],c]);x=verts[i]@axes.T;y=verts[j]@axes.T;gap=float(np.max(np.maximum(x.min(0)-y.max(0),y.min(0)-x.max(0))));rows.append({'pair':[j,i],'separation':gap})
r={'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':'COLLIDING' if min(q['separation']for q in rows)<-.001 else 'SEPARATED_WITHIN_TOLERANCE','minimum_separation':min(q['separation']for q in rows),'overlapping_pairs':[q for q in rows if q['separation']<-.001],'pairs':rows,'limitations':['Separation does not establish stable support or continuous trajectories.']};(p.parent/'pair-audit.json').write_text(json.dumps(r,indent=2)+'\n');print({k:v for k,v in r.items()if k!='pairs'})

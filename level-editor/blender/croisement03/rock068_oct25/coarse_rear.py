"""Propose independent coarse hidden boundaries while preserving the detailed observed front."""
from pathlib import Path
import json,numpy as np
from matplotlib.path import Path as Poly
WT=Path(__file__).resolve().parents[4];D=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/rock068-repair-oct25-v1';O=D/'coarse-rear-v12';O.mkdir(exist_ok=True);source=json.loads((D/'vector-simple-v11/contours.json').read_text());result={}
for name,data in source.items():
 result[name]=[]
 for loop in data['loops']:
  original=np.array(loop,float);q=original.copy();inside=Poly(original)
  while len(q)>6:
   choices=[]
   for i,b in enumerate(q):
    a=q[i-1];c=q[(i+1)%len(q)];v=c-a;length=np.linalg.norm(v)
    if length<1e-8:continue
    deviation=abs(v[0]*(b-a)[1]-v[1]*(b-a)[0])/length
    if deviation>3:continue
    samples=a[None,:]+np.linspace(.001,.999,max(7,int(length*4)))[:,None]*v
    if not inside.contains_points(samples,radius=.001).all():continue
    choices.append((deviation*length,i))
   if not choices:break
   q=np.delete(q,min(choices)[1],axis=0)
  result[name].append({'source_vertices':len(original),'rear_vertices':len(q),'rear_loop':q.tolist(),'scope':'Unapproved hidden boundary proposal. Front remains unchanged; independent mesh and nonuniform side correspondence still pending.'})
(O/'proposed-rear-contours.json').write_text(json.dumps(result,indent=2)+'\n');print({k:[(r['source_vertices'],r['rear_vertices']) for r in rows] for k,rows in result.items()})

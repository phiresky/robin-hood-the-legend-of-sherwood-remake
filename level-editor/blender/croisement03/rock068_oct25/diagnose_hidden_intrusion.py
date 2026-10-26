"""Identify hidden triangles that cover native pixels above the retained observed surface."""
from pathlib import Path
import sys,json,numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'coarse-rear-v12';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
old=np.array(Image.open(D/'vector-simple-v11/native-with078.png'));new=np.array(Image.open(O/'native-with078.png'));ys,xs=np.where(np.any(old!=new,axis=2));points=np.c_[xs+117+.5,ys+684+.5];doc,buf=glbio.load(O/'model.glb');S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));rows=[]
for mesh in doc['meshes']:
 if mesh.get('name') not in ['building-068','building-069']:continue
 hits=[]
 for pi,prim in enumerate(mesh['primitives']):
  v=glbio.accessor(doc,buf,prim['attributes']['POSITION']);xy=np.c_[v[:,0]+239,(1500-v[:,1])*S-v[:,2]*C];faces=glbio.accessor(doc,buf,prim['indices']).reshape(-1,3);q=xy[faces];ab=q[:,1]-q[:,0];ac=q[:,2]-q[:,0];den=ab[:,0]*ac[:,1]-ab[:,1]*ac[:,0]
  for pt in points:
   d=pt-q[:,0];u=np.divide(d[:,0]*ac[:,1]-d[:,1]*ac[:,0],den,out=np.full(len(den),-1.),where=abs(den)>1e-8);w=np.divide(ab[:,0]*d[:,1]-ab[:,1]*d[:,0],den,out=np.full(len(den),-1.),where=abs(den)>1e-8);mask=(u>=-1e-6)&(w>=-1e-6)&(u+w<=1+1e-6);idx=np.where(mask)[0]
   if len(idx):
    height=(v[faces[idx,0],2]*(1-u[idx]-w[idx])+v[faces[idx,1],2]*u[idx]+v[faces[idx,2],2]*w[idx])*C;best=np.argmax(height);hits.append({'point':pt.tolist(),'primitive':pi,'triangle':int(idx[best]),'height':float(height[best]),'vertices':faces[idx[best]].tolist()})
 for pt in points.tolist():
  own=[h for h in hits if h['point']==pt];front=[h for h in own if h['primitive']==0];back=[h for h in own if h['primitive']==1]
  if front and back and back[0]['height']>front[0]['height']+1e-5:rows.append({'node':mesh['name'],'point':pt,'excess_game_height':back[0]['height']-front[0]['height'],'hidden_triangle':back[0]['triangle'],'vertices':back[0]['vertices']})
(O/'hidden-intrusion.json').write_text(json.dumps(rows,indent=2)+'\n');print({'intrusions':len(rows),'max_height':max((r['excess_game_height'] for r in rows),default=0),'triangles':len(set((r['node'],r['hidden_triangle']) for r in rows))})

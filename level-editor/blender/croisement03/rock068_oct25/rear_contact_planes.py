"""Focused rear and low-angle contact diagnostics for the current rock plane hypothesis."""
from pathlib import Path
import json,sys,numpy as np
from collections import Counter
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';H=B/'rocks-completion-oct24-v1';D=B/'rock068-repair-oct25-v1';O=D/'planes-v5b';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
p=O/'model.glb';doc,buf=glbio.load(p);mesh=next(m for m in doc['meshes'] if m['name']=='building-068');verts={};faces=[];coords=[]
for prim in mesh['primitives'][:2]:
 v=glbio.accessor(doc,buf,prim['attributes']['POSITION']);t=glbio.accessor(doc,buf,prim['indices']).reshape(-1,3)
 for tri in t:
  f=[]
  for i in tri:
   key=tuple(v[i]);idx=verts.setdefault(key,len(verts));f.append(idx)
  faces.append(f)
a=np.array(list(verts));f=np.array(faces);edges=Counter();directed=Counter()
for tri in faces:
 for u,v in zip(tri,tri[1:]+tri[:1]):edges[tuple(sorted((u,v)))]+=1;directed[(u,v)]+=1
report={'boundary_edges':sum(x==1 for x in edges.values()),'overshared_edges':sum(x>2 for x in edges.values()),'directed_duplicate_edges':sum(x>1 for x in directed.values()),'below_ground_vertices':int((a[:,2]<-1e-6).sum()),'ground_vertices':int((np.abs(a[:,2])<1e-6).sum()),'zero_area_triangles':int((np.linalg.norm(np.cross(a[f[:,1]]-a[f[:,0]],a[f[:,2]]-a[f[:,0]]),axis=1)<1e-10).sum()),'limits':'Ground plane check only; neighboring terrain contact still needs contextual validation.'};assert report['boundary_edges']==report['overshared_edges']==report['directed_duplicate_edges']==report['below_ground_vertices']==report['zero_area_triangles']==0,report;(O/'topology-contact.json').write_text(json.dumps(report,indent=2)+'\n')
sys.path.insert(0,str(WT/'level-editor/refinement'));from render_slots import acquire,release
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 job=json.loads((O/'focused-job.json').read_text());job['out']=str(O/'rear-contact-solid');(O/'rear-contact-job.json').write_text(json.dumps(job,indent=2)+'\n')
 source=(H/'tools/orbit_render.py').read_text().replace("for mode in ('textured', 'solid'):","for mode in ('solid',):").replace('for i in range(8):','for i in [4,1]:').replace('d = np.array([math.sin(i * math.pi / 4) * C, -math.cos(i * math.pi / 4) * C, S])','el=math.radians(15 if i==1 else 35)\n            d = np.array([math.sin(i * math.pi / 4) * math.cos(el), -math.cos(i * math.pi / 4) * math.cos(el), math.sin(el)])');ns={'__file__':str(H/'tools/orbit_render.py'),'__name__':'focused'};exec(compile(source,str(H/'tools/orbit_render.py'),'exec'),ns);ns['main'](str(O/'rear-contact-job.json'))
finally:release()

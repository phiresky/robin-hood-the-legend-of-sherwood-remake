"""Validate physical body topology independently of source-ground receivers."""
from pathlib import Path
from collections import Counter
import sys,json,hashlib,numpy as np
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'rock068-repair-oct25-v1'/(sys.argv[1] if len(sys.argv)>1 else 'vector-domain-v9');sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
p=O/'model.glb';doc,buf=glbio.load(p);reports=[]
for name in ['building-068','building-069']:
 mesh=next(m for m in doc['meshes'] if m['name']==name);vertices={};faces=[]
 for primitive in mesh['primitives']:
  v=glbio.accessor(doc,buf,primitive['attributes']['POSITION']);idx=glbio.accessor(doc,buf,primitive['indices']).reshape(-1,3)
  for tri in idx:faces.append([vertices.setdefault(tuple(v[i]),len(vertices)) for i in tri])
 v=np.array(list(vertices));f=np.array(faces);edges=Counter();directions=Counter()
 for tri in faces:
  for a,b in zip(tri,tri[1:]+tri[:1]):edges[tuple(sorted([a,b]))]+=1;directions[(a,b)]+=1
 report={'node':name,'boundary_edges':sum(n==1 for n in edges.values()),'overshared_edges':sum(n>2 for n in edges.values()),'directed_duplicate_edges':sum(n>1 for n in directions.values()),'below_ground_vertices':int((v[:,2]<-1e-6).sum()),'zero_area_triangles':int((np.linalg.norm(np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]]),axis=1)<1e-10).sum())};assert all(value==0 for key,value in report.items() if key!='node'),report;reports.append(report)
(O/'body-topology.json').write_text(json.dumps({'model_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':'BOTH_STONE_BODIES_CLOSED','receivers_excluded':True,'bodies':reports},indent=2)+'\n');print(reports)

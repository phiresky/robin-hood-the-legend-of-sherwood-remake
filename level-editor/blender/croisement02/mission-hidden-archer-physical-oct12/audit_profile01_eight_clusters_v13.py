"""Check every observed source center against each complete inferred state volume."""
from pathlib import Path
from collections import defaultdict
import hashlib,json
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/eight-clusters-source-margin-v13'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
for record in json.loads((BASE/'inputs.json').read_text())['rows']:
 phase=record['phase'];model=BASE/phase/'solid-mesh.npz';data=np.load(model)
 q=data['art_depth_vertices'];faces=data['triangles'];tri=q[faces]
 bins=defaultdict(list)
 for i,(lo,hi) in enumerate(zip(np.floor(tri[:,:,:2].min(1)).astype(int),np.floor(tri[:,:,:2].max(1)).astype(int))):
  for x in range(lo[0],hi[0]+1):
   for y in range(lo[1],hi[1]+1):bins[(x,y)].append(i)
 source=ROOT/record['source'];assert sha(source)==record['source_sha256']
 raw=np.asarray(Image.open(source).convert('RGBA'));rgb=raw[:,:,:3].astype(np.uint16)
 key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3)
 known=(raw[:,:,3]>0)&(key!=0x7c0)&(key!=31)
 frame=record['frame'];assert int(known.sum())==frame['body_pixels']
 missing=[];thickness=[];cosines=[];grazing=[]
 normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);normalcos=normals[:,2]/np.linalg.norm(normals,axis=1)
 for y,x in np.argwhere(known):
  point=np.array([x+frame['top_left'][0]+.5,y+frame['top_left'][1]+.5])
  ids=np.array(bins.get(tuple(np.floor(point).astype(int)),[]),int);t=tri[ids]
  u=t[:,1,:2]-t[:,0,:2];v=t[:,2,:2]-t[:,0,:2];w=point-t[:,0,:2]
  den=u[:,0]*v[:,1]-u[:,1]*v[:,0];ok=abs(den)>1e-12
  a=np.divide(w[:,0]*v[:,1]-w[:,1]*v[:,0],den,out=np.zeros(len(t)),where=ok)
  b=np.divide(u[:,0]*w[:,1]-u[:,1]*w[:,0],den,out=np.zeros(len(t)),where=ok)
  inside=ok&(a>=-1e-9)&(b>=-1e-9)&(a+b<=1+1e-9)
  if not inside.any():missing.append(point.tolist())
  else:
   z=t[:,0,2]+a*(t[:,1,2]-t[:,0,2])+b*(t[:,2,2]-t[:,0,2]);thickness.append(float(np.ptp(z[inside])));hitids=np.flatnonzero(inside);nearest=hitids[np.argmax(z[inside])];cosines.append(float(normalcos[ids[nearest]]));
   if cosines[-1]<.05:grazing.append(dict(point=point.tolist(),depth=float(z[nearest]),cosine=cosines[-1],face=int(ids[nearest])))
 topology=json.loads((BASE/phase/'topology-and-interpretation.json').read_text())
 assert topology['closed_components']==1 and topology['boundary_edges']==0 and topology['nonmanifold_edges']==0
 rows.append(dict(phase=phase,model_sha256=sha(model),source_sha256=sha(source),source_pixels=int(known.sum()),covered=int(known.sum())-len(missing),missing=missing,grazing=grazing,source_nearest_cosine_min=min(cosines),source_below_floor05=sum(c<.05 for c in cosines),source_below02=sum(c<.2 for c in cosines),closed_components=1,minimum_observed_ray_thickness=min(thickness),median_observed_ray_thickness=float(np.median(thickness))))
report=dict(status='HOLD_MISSING_SOURCE_GEOMETRY' if any(r['missing'] for r in rows) else 'INITIAL_SOURCE_DOMAIN_COVERED',rows=rows,limits=['Geometry coverage only. Exact saved materials, full eight-view shape review, attachment, native draw order, GPU and runtime not qualified.','Lobe count and hidden volume inferred; all four states still require geometry approval.'])
(BASE/'coverage-cosine-diagnostic-v1.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report))

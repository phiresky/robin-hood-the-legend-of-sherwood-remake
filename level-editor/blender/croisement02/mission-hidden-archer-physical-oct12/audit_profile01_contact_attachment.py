"""Identify opaque retained-surface samples inside each new closed body."""
from pathlib import Path
import json,io
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';model=B/'contact-candidate-v5/initial.glb';d,b=load(model);angle=np.deg2rad(35);retained=[]
for ni in [0,1,2]:
 node=d['nodes'][ni]
 for pi,p in enumerate(d['meshes'][node['mesh']]['primitives']):
  v=arr(d,b,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@matrix(node).T)[:,:3];q=np.c_[v[:,0],v[:,2]*np.sin(angle)-v[:,1]*np.cos(angle),v[:,1]*np.sin(angle)+v[:,2]*np.cos(angle)];indices=arr(d,b,p['indices']).reshape(-1,3);uv=arr(d,b,p['attributes']['TEXCOORD_0'])[indices];image=np.array(Image.open(io.BytesIO(image_bytes(d,b,p['material']))).convert('RGBA'));retained.append((ni,pi,p,q[indices],uv,image))
rows=[]
for group in ['left','right']:
 for role in ['owner','receiver']:
  spec=json.loads((B/f'contact-physical-plan-v1/{group}-{role}.json').read_text());control=spec['controls'][0];center=(np.array(control['start'])+np.array(control['end']))/2;body=np.load(B/f'contact-prototype-v2/{group}-{role}/solid-mesh.npz');vertices=body['art_depth_vertices'];tri=vertices[body['triangles']];normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);normal/=np.linalg.norm(normal,axis=1)[:,None];samples=[]
  for ni,pi,p,t,uv,image in retained:
   candidate=(t.max(1)>=vertices.min(0)).all(1)&(t.min(1)<=vertices.max(0)).all(1)
   for index in np.flatnonzero(candidate):
    # Centroid and three edge midpoints are explicit finite material samples;
    # their presence proves overlap, their absence does not prove a gap.
    for bary in [np.array([1/3]*3),np.array([.5,.5,0]),np.array([.5,0,.5]),np.array([0,.5,.5])]:
     point=bary@t[index];inside=np.max(np.einsum('ij,ij->i',normal,point-tri[:,0]))<=1e-7
     if not inside:continue
     texture=bary@uv[index];xy=np.floor(texture*[image.shape[1],image.shape[0]]).astype(int);xy=np.clip(xy,[0,0],[image.shape[1]-1,image.shape[0]-1]);rgba=image[xy[1],xy[0]];material=d['materials'][p['material']];cut=material.get('alphaCutoff',.5)if material.get('alphaMode')=='MASK' else 0
     if rgba[3]/255<=cut:continue
     samples.append(dict(node=ni,primitive=pi,triangle=int(index),material=material['name'],art_depth_point=point.tolist(),rgba=rgba.tolist(),distance_to_body_center=float(np.linalg.norm(point-center))))
  samples.sort(key=lambda x:x['distance_to_body_center']);rows.append(dict(group=group,role=role,opaque_retained_samples_inside_closed_body=len(samples),nearest_samples=samples[:4]))
report=dict(status='OPAQUE_RETAINED_SURFACE_INTERSECTION_EVIDENCE',model_sha256=sha(model),rows=rows,limits=['Positive samples demonstrate physical volume overlap with opaque retained geometry.','Contact with inferred crown backs is not evidence of an observed woody branch; material identity is explicit.','No claim of welded topology between separate source/receiver/parent nodes.','Initial pose only; animated pose contact and saved oblique review remain separate.']);(model.parent/'attachment-samples.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['group'],r['role'],r['opaque_retained_samples_inside_closed_body'])for r in rows])

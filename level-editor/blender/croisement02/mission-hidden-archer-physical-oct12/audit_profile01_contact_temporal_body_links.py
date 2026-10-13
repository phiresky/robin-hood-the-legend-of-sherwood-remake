"""Sample alpha-positive intersections of new closed owner/receiver bodies."""
from pathlib import Path
import json,io
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from audit_retained_receiver_leaf_proof import image_bytes
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';rows=[];plan=json.loads((B/'contact-physical-plan-v1/source-and-depth-plan.json').read_text())
for phase in range(14):
 model=B/f'contact-candidate-v5/temporal-v1/frame-{phase:02}.glb';d,b=load(model)
 for group,owner_node,receiver_node in [('left',3,4),('right',5,6)]:
  body=np.load(B/f'contact-prototype-v2/{group}-owner/solid-mesh.npz');v=body['art_depth_vertices'].copy();group_plan=plan['groups'][0 if group=='left' else 1];v[:,:2]+=np.array(group_plan['observations'][phase]['centroid'])-np.array(group_plan['observations'][0]['centroid']);t=v[body['triangles']];normal=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]);normal/=np.linalg.norm(normal,axis=1)[:,None];receiver=np.load(B/f'contact-prototype-v2/{group}-receiver/solid-mesh.npz');rt=receiver['art_depth_vertices'][receiver['triangles']];owner_material=d['meshes'][d['nodes'][owner_node]['mesh']]['primitives'][0]['material'];receiver_material=d['meshes'][d['nodes'][receiver_node]['mesh']]['primitives'][0]['material'];owner_image=np.array(Image.open(io.BytesIO(image_bytes(d,b,owner_material))).convert('RGBA'));receiver_image=np.array(Image.open(io.BytesIO(image_bytes(d,b,receiver_material))).convert('RGBA'));samples=[]
  for index,triangle in enumerate(rt):
   for bary in [np.array([1/3]*3),np.array([.5,.5,0]),np.array([.5,0,.5]),np.array([0,.5,.5])]:
    point=bary@triangle
    if np.max(np.einsum('ij,ij->i',normal,point-t[:,0]))>1e-7:continue
    x,y=np.floor(point[:2]).astype(int)
    if owner_image[y,x,3]<128 or receiver_image[y,x,3]<128:continue
    samples.append(dict(receiver_triangle=index,art_depth_point=point.tolist(),owner_alpha=int(owner_image[y,x,3]),receiver_alpha=int(receiver_image[y,x,3])))
  rows.append(dict(phase=phase,group=group,receiver_surface_samples_inside_owner=len(samples),samples=samples[:8]))
 print(phase,[(r['group'],r['receiver_surface_samples_inside_owner'])for r in rows[-2:]],flush=True)
(B/'contact-candidate-v5/temporal-v1/body-link-samples.json').write_text(json.dumps(dict(status='ALL14_ALPHA_POSITIVE_BODY_LINK_SAMPLES',rows=rows,limits=['Positive samples identify volume intersections, not welded topology or observed wood.','Finite samples cannot prove absence of other gaps.']),indent=2)+'\n')

"""Find source-visible support ray intersections on the retained wood."""
from pathlib import Path
import json,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'four-volumes-v1';model=B/'downstream/level-editor/library/3d-assets/croisement02/croisement02-tree-00/model.glb';d,raw=load(model);qualification=json.loads((B/'qualification.json').read_text())['rows'][0];placement=next(x['placement']for x in qualification['bounds_candidates']if x['id']=='croisement02-tree-00')['transform'];angle=np.deg2rad(35);parents={child:i for i,n in enumerate(d['nodes'])for child in n.get('children',[])}
def world(i):return (world(parents[i])if i in parents else np.eye(4))@matrix(d['nodes'][i])
triangles=[]
for ni,n in enumerate(d['nodes']):
 if 'mesh'not in n:continue
 for pi,p in enumerate(d['meshes'][n['mesh']]['primitives']):
  material=d['materials'][p['material']].get('name','')
  if 'wood'not in material.lower():continue
  v=arr(d,raw,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@world(ni).T)[:,:3];v+=np.array([placement['dx'],placement['dz'],placement['dy']/np.sin(angle)]);v=np.c_[v[:,0],v[:,2]*np.sin(angle)-v[:,1]*np.cos(angle),v[:,1]*np.sin(angle)+v[:,2]*np.cos(angle)];ix=arr(d,raw,p['indices']).reshape(-1,3)
  triangles.extend((ni,pi,i,material,t)for i,t in enumerate(v[ix]))
rows=[]
for record in json.loads((BASE/'inputs.json').read_text())['rows']:
 source=ROOT/record['source'];pixels=np.asarray(Image.open(source).convert('RGBA'));rgb=pixels[:,:,:3].astype(np.uint16);key=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);known=(pixels[:,:,3]>0)&(key!=0x7c0)&(key!=31);points=np.argwhere(known)[:,::-1]+np.array(record['frame']['top_left'])+.5;hits=[]
 for ni,pi,ti,material,t in triangles:
  u=t[1,:2]-t[0,:2];v=t[2,:2]-t[0,:2];w=points-t[0,:2];den=u[0]*v[1]-u[1]*v[0]
  if abs(den)<1e-12:continue
  a=(w[:,0]*v[1]-w[:,1]*v[0])/den;b=(u[0]*w[:,1]-u[1]*w[:,0])/den
  for j in np.flatnonzero((a>=0)&(b>=0)&(a+b<=1)):
   depth=t[0,2]+a[j]*(t[1,2]-t[0,2])+b[j]*(t[2,2]-t[0,2]);point=[*points[j],depth];hits.append(dict(node=ni,primitive=pi,triangle=ti,material=material,point=point,distance_to_old_anchor=float(np.linalg.norm(np.array(point)-[195.54598036398917,139.42889591131896,448.7322171873183]))))
 hits.sort(key=lambda h:h['distance_to_old_anchor']);rows.append(dict(phase=record['phase'],visible_wood_ray_hits=len(hits),nearest=hits[:20]))
report=dict(status='DIAGNOSTIC_NOT_ATTACHMENT_PROOF',model_sha256=sha(model),rows=rows,limits=['Wood geometric ray intersections are not alpha or native draw-order proof.','Any replacement support remains inferred and requires a fresh material contact check.'])
(BASE/'visible-wood-contact-diagnostic-v1.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['phase'],r['visible_wood_ray_hits'],r['nearest'][:1])for r in rows])

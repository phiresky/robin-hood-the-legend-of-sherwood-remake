"""Compare the support hypothesis to the correctly pinned Tree00 scene."""
from pathlib import Path
import json,numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';model=B/'downstream/level-editor/library/3d-assets/croisement02/croisement02-tree-00/model.glb';assert sha(model)=='373816ac87b6af8448f604f94ae023b8ed8a5a272bbccc202fde81e82c543b81';d,raw=load(model);q=json.loads((B/'qualification.json').read_text())['rows'][0];placement=next(x['placement']for x in q['bounds_candidates']if x['id']=='croisement02-tree-00')['transform'];angle=np.deg2rad(35);parents={child:i for i,n in enumerate(d['nodes'])for child in n.get('children',[])}
def world(i):return (world(parents[i])if i in parents else np.eye(4))@matrix(d['nodes'][i])
rows=[]
for phase in ['initial','transition-0','transition-1','applied']:
 spec=json.loads((B/f'support-prototype-specs-v1/{phase}-tapered-v3.json').read_text());anchor=np.array(spec['controls'][0]['start']);parts=[]
 for ni,n in enumerate(d['nodes']):
  if 'mesh'not in n:continue
  distances=[];ray_hits=[];closest=[]
  for pi,p in enumerate(d['meshes'][n['mesh']]['primitives']):
   v=arr(d,raw,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@world(ni).T)[:,:3];v+=np.array([placement['dx'],placement['dz'],placement['dy']/np.sin(angle)]);v=np.c_[v[:,0],v[:,2]*np.sin(angle)-v[:,1]*np.cos(angle),v[:,1]*np.sin(angle)+v[:,2]*np.cos(angle)];distances.append(float(np.linalg.norm(v-anchor,axis=1).min()));ix=arr(d,raw,p['indices']).reshape(-1,3);t=v[ix]
   ab=t[:,1]-t[:,0];ac=t[:,2]-t[:,0];normal=np.cross(ab,ac);norm2=(normal*normal).sum(1);projection=anchor-normal*np.divide(((anchor-t[:,0])*normal).sum(1),norm2,out=np.zeros(len(t)),where=norm2>1e-20)[:,None];delta=projection-t[:,0];aa=(ab*ab).sum(1);cc=(ac*ac).sum(1);ad=(ab*ac).sum(1);denom=aa*cc-ad*ad;u0=np.divide((delta*ab).sum(1)*cc-(delta*ac).sum(1)*ad,denom,out=np.zeros(len(t)),where=abs(denom)>1e-20);v0=np.divide((delta*ac).sum(1)*aa-(delta*ab).sum(1)*ad,denom,out=np.zeros(len(t)),where=abs(denom)>1e-20);inside=(u0>=0)&(v0>=0)&(u0+v0<=1)&(norm2>1e-20);surface=projection.copy();distance=np.linalg.norm(surface-anchor,axis=1);distance[~inside]=np.inf
   for a0,b0 in [(0,1),(1,2),(2,0)]:
    edge=t[:,b0]-t[:,a0];fraction=np.clip(np.divide(((anchor-t[:,a0])*edge).sum(1),(edge*edge).sum(1),out=np.zeros(len(t)),where=(edge*edge).sum(1)>0),0,1);point=t[:,a0]+fraction[:,None]*edge;dd=np.linalg.norm(point-anchor,axis=1);take=dd<distance;surface[take]=point[take];distance[take]=dd[take]
   near=int(np.argmin(distance));closest.append(dict(primitive=pi,triangle=near,distance=float(distance[near]),art_depth_point=surface[near].tolist(),material=d['materials'][p['material']].get('name')))
   u=t[:,1,:2]-t[:,0,:2];w=t[:,2,:2]-t[:,0,:2];a=anchor[:2]-t[:,0,:2];den=u[:,0]*w[:,1]-u[:,1]*w[:,0];valid=abs(den)>1e-12;beta=np.divide(a[:,0]*w[:,1]-a[:,1]*w[:,0],den,out=np.zeros_like(den),where=valid);gamma=np.divide(u[:,0]*a[:,1]-u[:,1]*a[:,0],den,out=np.zeros_like(den),where=valid);inside=valid&(beta>=0)&(gamma>=0)&(beta+gamma<=1)
   for i in np.flatnonzero(inside):ray_hits.append(dict(primitive=pi,triangle=int(i),camera_depth=float(t[i,:,2]@np.array([1-beta[i]-gamma[i],beta[i],gamma[i]]))))
  parts.append(dict(node=ni,name=n['name'],nearest_vertex_distance=min(distances),nearest_triangle_surface=min(closest,key=lambda x:x['distance']),geometric_ray_hits=ray_hits))
 rows.append(dict(phase=phase,anchor_art_depth=anchor.tolist(),parts=parts))
report=dict(status='EXACT_TREE00_ATTACHMENT_DIAGNOSIS_NOT_ALPHA_OR_CONTACT_PASS',model=dict(path=str(model),sha256=sha(model)),placement=placement,rows=rows,limits=['Nearest vertex is an upper bound, not exact surface distance.','Geometric ray crossings do not assert opacity or native contributor identity.','Earlier named Tree00 diagnostic from Tree04 is excluded.','Support axis/depth remain inferred and require physical review.']);out=B/'exact-tree00-attachment-diagnosis-v1.json';out.write_text(json.dumps(report,indent=2)+'\n');print([(r['phase'],[(p['name'],p['nearest_triangle_surface'])for p in r['parts']])for r in rows])

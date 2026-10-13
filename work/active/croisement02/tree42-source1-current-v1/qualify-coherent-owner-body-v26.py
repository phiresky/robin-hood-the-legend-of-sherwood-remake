from pathlib import Path
import json,struct,hashlib,collections
import numpy as np
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v26';O.mkdir(exist_ok=True);rows=[]
for phase in range(14):
 path=B/f'coherent-owner-body-v25/phase-{phase:02}.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];original_json=json.loads(raw[20:20+n]);
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 position_refs=set()
 for mesh in g['meshes']:
  for p in mesh['primitives']:
   position_refs.add(p['attributes']['POSITION'])
   for t in p.get('targets',[]):position_refs.add(t['POSITION'])
 updates=[]
 for i in sorted(position_refs):
  if 'min'not in g['accessors'][i]or'max'not in g['accessors'][i]:
   a=acc(i);g['accessors'][i]['min']=a.min(0).tolist();g['accessors'][i]['max']=a.max(0).tolist();updates.append(i)
 check=json.loads(json.dumps(g))
 for i in updates:
  for k in ['min','max']:
   if k not in original_json['accessors'][i]:check['accessors'][i].pop(k)
 assert check==original_json
 p=g['meshes'][0]['primitives'][0];base=acc(p['attributes']['POSITION']);pos=base+(acc(p['targets'][phase-1]['POSITION'])if phase else 0);tri=acc(p['indices']).astype(int).reshape(-1,3);t=pos[tri];area=np.linalg.norm(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]),axis=1)/2;edges=np.sort(np.r_[tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]],axis=1);_,counts=np.unique(edges,axis=0,return_counts=True);parent=np.arange(len(pos))
 def find(a):
  while parent[a]!=a:parent[a]=parent[parent[a]];a=parent[a]
  return a
 for u,v in edges:
  u=find(u);v=find(v)
  if u!=v:parent[v]=u
 labels=np.array([find(i)for i in range(len(pos))]);comps=np.unique(labels);volumes=[]
 for label in comps:
  selected=np.flatnonzero(labels[tri[:,0]]==label);tt=t[selected];center=pos[labels==label].mean(0);q=tt-center;volumes.append(float(np.einsum('ij,ij->i',q[:,0],np.cross(q[:,1],q[:,2])).sum()/6))
 js=json.dumps(g,separators=(',',':')).encode();js+=b' '*((-len(js))%4);out=struct.pack('<III',0x46546c67,2,28+len(js)+len(blob))+struct.pack('<II',len(js),0x4e4f534a)+js+struct.pack('<II',len(blob),0x004e4942)+blob;(O/f'phase-{phase:02}.glb').write_bytes(out);r={'phase':phase,'sha256':hashlib.sha256(out).hexdigest(),'source_v25_sha256':hashlib.sha256(raw).hexdigest(),'binary_sha256':hashlib.sha256(blob).hexdigest(),'only_added_bounds_accessors':updates,'vertices':len(pos),'triangles':len(tri),'closed_edge_incidence_two':bool(np.all(counts==2)),'connected_closed_components':len(comps),'minimum_triangle_area':float(area.min()),'degenerate_triangles_below_1e_minus12':int((area<1e-12).sum()),'minimum_signed_component_volume':min(volumes),'nonpositive_component_volumes':sum(v<=0 for v in volumes)};rows.append(r);print({k:v for k,v in r.items()if k not in ['only_added_bounds_accessors','sha256','source_v25_sha256','binary_sha256']},flush=True)
(O/'saved-topology-and-representation-proof.json').write_text(json.dumps({'status':'SAVED_MODEL_TOPOLOGY_AND_JSON_BOUNDS_REPAIR','geometry_material_animation_binary_unchanged_from_v25':True,'cpu_v25_raster_evidence_applies':'Exact binary and all non-bounds JSON fields unchanged. No new appearance claim.','limits':['Connected component count is disclosed; topology closure does not prove natural shape or absence of collisions.','Private grouped moving foliage still needs oblique visual/contact review and independent full native attribution.'],'rows':rows},indent=2)+'\n')

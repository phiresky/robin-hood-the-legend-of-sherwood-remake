"""Audit fresh saved topology and exact retained receiver data without rendering."""
from pathlib import Path
from collections import Counter
import hashlib,json
import numpy as np
from build_retained_receiver_leaf_proof import load,arr,INPUT,OUT,sha

def image_bytes(d,b,material):
 m=d['materials'][material];i=d['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']]['source'];v=d['bufferViews'][d['images'][i]['bufferView']];return b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']]
def material_semantics(d,i):
 m=json.loads(json.dumps(d['materials'][i]));m['pbrMetallicRoughness']['baseColorTexture']['index']=0
 if 'emissiveTexture'in m:m['emissiveTexture']['index']=0
 return m

def main():
 source=INPUT/'untouched-bounded-comparator.glb';original,ob=load(source);report=json.loads((OUT/'construction.json').read_text());rows=[]
 for row in report['frames']:
  path=Path(row['model']);assert sha(path)==row['sha256'];d,b=load(path)
  assert d['nodes'][1]['matrix']==original['nodes'][0]['matrix']
  for old,new in zip(original['meshes'][0]['primitives'],d['meshes'][1]['primitives']):
   assert np.array_equal(arr(original,ob,old['indices']),arr(d,b,new['indices']))
   for key in old['attributes']:
    oi,ni=old['attributes'][key],new['attributes'][key];assert np.array_equal(arr(original,ob,oi),arr(d,b,ni));assert original['accessors'][oi].get('normalized')==d['accessors'][ni].get('normalized')
   for ot,nt in zip(old['targets'],new['targets']):assert np.array_equal(arr(original,ob,ot['POSITION']),arr(d,b,nt['POSITION']))
   assert image_bytes(original,ob,old['material'])==image_bytes(d,b,new['material'])
   assert material_semantics(original,old['material'])==material_semantics(d,new['material'])
  native,nb=load(INPUT/f'temporal-native-materials-v3/frame-{row["frame"]:02}.glb');assert image_bytes(native,nb,native['meshes'][0]['primitives'][0]['material'])==image_bytes(d,b,d['meshes'][0]['primitives'][0]['material'])
  sampler=d['animations'][0]['samplers'][0];times=arr(d,b,sampler['input']).reshape(-1);weights=arr(d,b,sampler['output']).reshape(len(times),-1);ws=weights[row['frame']]
  triangles=[]
  for primitive in d['meshes'][0]['primitives']:
   points=arr(d,b,primitive['attributes']['POSITION']).copy()
   for target,w in zip(primitive['targets'],ws):points+=arr(d,b,target['POSITION'])*w
   triangles.extend(points.reshape(-1,3,3))
  triangles=np.array(triangles);areas=np.linalg.norm(np.cross(triangles[:,1]-triangles[:,0],triangles[:,2]-triangles[:,0]),axis=1)/2
  edges=Counter();directed=Counter();face_edges={}
  for face,triangle in enumerate(triangles):
   keys=[tuple(np.round(p,4))for p in triangle]
   for a,c in [(0,1),(1,2),(2,0)]:
    edge=tuple(sorted([keys[a],keys[c]]));edges[edge]+=1;directed[(keys[a],keys[c])]+=1;face_edges.setdefault(edge,[]).append(face)
  parents=list(range(len(triangles)))
  def find(i):
   while parents[i]!=i:parents[i]=parents[parents[i]];i=parents[i]
   return i
  for faces in face_edges.values():
   for face in faces[1:]:parents[find(face)]=find(faces[0])
  components=len({find(i)for i in range(len(triangles))})
  bad=sum(v!=2 for v in edges.values());unbalanced=sum(directed[(a,c)]!=directed[(c,a)]for a,c in edges)
  rows.append({'frame':row['frame'],'triangles':len(triangles),'connected_closed_fragments':components,'edges':len(edges),'non_two_manifold_edges':bad,'winding_imbalances':unbalanced,'degenerate_faces':int((areas==0).sum()),'minimum_triangle_area':float(areas.min()),'receiver_geometry_material_uv_morph_exact':True,'native_image_bytes_exact':True})
  assert not bad and not unbalanced and (areas>0).all(),rows[-1]
 out={'status':'PASS_SAVED_CLOSED_OWNER_AND_EXACT_RETAINED_RECEIVER','source_sha256':sha(source),'rows':rows,'comparison_scope_unchanged':True,'original_depth_parity_claimed':False,'inferred_separation':report['inferred_separation'],'limits':report['limits']}
 (OUT/'saved-topology-and-preservation.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps({'status':out['status'],'frames':len(rows),'triangles':rows[0]['triangles'],'minimum_area':min(r['minimum_triangle_area']for r in rows)}))
if __name__=='__main__':main()

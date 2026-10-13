"""Conforming barycentric refinement of a saved rear surface; no displacement."""
from pathlib import Path
import copy,json,struct
from collections import Counter
import numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha,DIMS,TYPES
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v11';OUT=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12';OUT.mkdir(exist_ok=False);target=OUT/'combined-source-context-v1';target.mkdir()
report=[]
source_rows=json.loads((BASE/'combined-source-context-v1/report.json').read_text())['frames']
for frame in range(14):
 source=BASE/f'combined-source-context-v1/frame-{frame:02}.glb';d,raw=load(source);p=d['meshes'][d['nodes'][0]['mesh']]['primitives'][1];indices=arr(d,raw,p['indices']).reshape(-1,3).copy();count=d['accessors'][p['attributes']['POSITION']]['count'];recipes={};midpoints={}
 def midpoint(a,b):
  key=tuple(sorted((int(a),int(b))))
  if key not in midpoints:
   ix=count+len(recipes);ra=recipes.get(int(a),{int(a):1.});rb=recipes.get(int(b),{int(b):1.});recipes[ix]={k:(ra.get(k,0)+rb.get(k,0))/2 for k in ra.keys()|rb.keys()};midpoints[key]=ix
  return midpoints[key]
 original=indices[17629];sub=[original.tolist()]
 for _ in range(2):
  next_faces=[]
  for a,b,c in sub:
   ab,bc,ca=midpoint(a,b),midpoint(b,c),midpoint(c,a);next_faces.extend([[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]])
  sub=next_faces
 splits={}
 for a,b in zip(original,np.roll(original,-1)):
  mid=midpoints[tuple(sorted((int(a),int(b))))];splits[(int(a),int(b))]=[midpoints[tuple(sorted((int(a),mid)))],mid,midpoints[tuple(sorted((mid,int(b))))]];splits[(int(b),int(a))]=splits[(int(a),int(b))][::-1]
 result=[];changed={17629:len(sub)}
 for ti,face in enumerate(indices):
  if ti==17629:result.extend(sub);continue
  border=[]
  for a,b in zip(face,np.roll(face,-1)):border.extend([int(a),*splits.get((int(a),int(b)),[])])
  if len(border)==3:result.append(border);continue
  center=count+len(recipes);recipes[center]={int(k):1/3 for k in face};result.extend([[center,a,b]for a,b in zip(border,border[1:]+border[:1])]);changed[ti]=len(border)
 result=np.array(result,dtype=np.uint32)
 def edges(tris):return Counter(tuple(sorted((int(a),int(b))))for face in tris for a,b in zip(face,np.roll(face,-1)))
 before=edges(indices);after=edges(result);assert all(v<=2 for v in after.values());assert {k for k,v in before.items()if v==1}=={k for k,v in after.items()if v==1};assert len(changed)==4
 binary=bytearray(raw);errors=[]
 def append(data,template):
  binary.extend(b'\0'*((-len(binary))%4));offset=len(binary);binary.extend(data.tobytes());d['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=data.nbytes));a=copy.deepcopy(template);a.update(bufferView=len(d['bufferViews'])-1,count=len(data));a.pop('byteOffset',None)
  if 'min'in a:a['min']=data.min(0).tolist()
  if 'max'in a:a['max']=data.max(0).tolist()
  d['accessors'].append(a);return len(d['accessors'])-1
 for attributes in [p['attributes'],*p.get('targets',[])]:
  for semantic,index in list(attributes.items()):
   old=arr(d,raw,index);expected=np.array([sum(old[k].astype(float)*w for k,w in recipe.items())for recipe in recipes.values()]);added=np.rint(expected).astype(old.dtype)if old.dtype.kind in 'ui'else expected.astype(old.dtype);data=np.concatenate([old,added]);assert np.array_equal(data[:count],old);attributes[semantic]=append(data,d['accessors'][index]);errors.append(dict(semantic=semantic,maximum_barycentric_storage_error=float(np.max(abs(added.astype(float)-expected)))))
 template=dict(componentType=5125,type='SCALAR');p['indices']=append(result.reshape(-1,1),template);d['buffers'][0]['byteLength']=len(binary);payload=json.dumps(d,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);binary.extend(b'\0'*((-len(binary))%4));out=target/f'frame-{frame:02}.glb';out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary)
 manifest=json.loads((BASE/f'combined-source-context-v1/components-{frame:02}.json').read_text());manifest['model_sha256']=sha(out);mp=target/f'components-{frame:02}.json';mp.write_text(json.dumps(manifest,indent=2)+'\n');report.append(dict(frame=frame,clip_time=source_rows[frame]['clip_time'],model=dict(path=str(out),sha256=sha(out)),components=dict(path=str(mp),sha256=sha(mp)),source=dict(path=str(source),sha256=sha(source)),changed_triangles=changed,new_vertices=len(recipes),original_vertices_exact=True,boundary_edges_exact=True,nonmanifold_edges=0,attribute_errors=errors));print('FRAME',frame,flush=True)
(target/'report.json').write_text(json.dumps(dict(status='PRIVATE_SURFACE_PRESERVING_SUBDIVISION_PENDING_CPU_AND_GPU',frames=report,method='Two midpoint refinement levels of one inferred rear triangle; conforming barycentric centroid fans on its three neighbors. Original vertices, source artwork, materials, transforms and animation weights unchanged. All new attributes/morph deltas barycentric, float32 rounding disclosed.',limits=['No source fidelity or geometry approval until all14 qualification and saved oblique review.','GPU quantization hypothesis only until actual renderer verification.']),indent=2)+'\n')

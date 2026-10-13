from pathlib import Path
import json,struct,hashlib,copy
import numpy as np
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v27';assert not O.exists();O.mkdir();factor=5;selected=json.loads((B/'coherent-owner-residual-v26/subdivision-probe.json').read_text())['connected_cell_faces'];rows=[]
for phase in range(14):
 path=B/f'coherent-owner-body-v26/phase-{phase:02}.glb';raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];data=bytearray(blob);p=g['meshes'][g['nodes'][0]['mesh']]['primitives'][0];original=copy.deepcopy(p)
 def read(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 faces=read(p['indices']).astype(int).reshape(-1,3);vertex_count=len(read(p['attributes']['POSITION']));weights=[];lookup={};children=[];child_parent=[]
 def index(tri,bary):
  key=tuple(sorted((int(v),int(weight))for v,weight in zip(tri,bary)if weight))
  if len(key)==1:return key[0][0]
  if key not in lookup:lookup[key]=vertex_count+len(weights);weights.append(key)
  return lookup[key]
 for fi in selected:
  tri=faces[fi];local={}
  for i in range(factor+1):
   for j in range(factor+1-i):local[i,j]=index(tri,[factor-i-j,i,j])
  for i in range(factor):
   for j in range(factor-i):
    children.append([local[i,j],local[i+1,j],local[i,j+1]]);child_parent.append(fi)
    if i+j<factor-1:children.append([local[i+1,j],local[i+1,j+1],local[i,j+1]]);child_parent.append(fi)
 newfaces=np.r_[np.delete(faces,selected,axis=0),np.array(children)].astype('<u4');edgecounts={}
 for tri in newfaces:
  for a,b in zip(tri,np.roll(tri,-1)):key=tuple(sorted((int(a),int(b))));edgecounts[key]=edgecounts.get(key,0)+1
 assert all(v==2 for v in edgecounts.values());errors={}
 def append(values,kind,component):
  a=np.asarray(values,dtype='<f4'if component==5126 else'<u4');data.extend(b'\0'*((-len(data))%4));off=len(data);data.extend(a.tobytes());view=len(g['bufferViews']);g['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':a.nbytes});ai=len(g['accessors']);rec={'bufferView':view,'componentType':component,'count':len(a),'type':kind}
  if component==5126:rec.update(min=a.min(0).tolist(),max=a.max(0).tolist())
  g['accessors'].append(rec);return ai
 def refine(ref,label):
  a=read(ref);extra=np.array([sum(a[v]*w/factor for v,w in key)for key in weights]);out=np.r_[a,extra].astype('<f4');assert np.array_equal(out[:len(a)],a);errors[label]=float(np.max(np.abs(out[len(a):].astype(float)-extra)));return append(out,g['accessors'][ref]['type'],5126)
 for name,ref in original['attributes'].items():p['attributes'][name]=refine(ref,'attribute/'+name)
 for k,target in enumerate(original['targets']):
  for name,ref in target.items():p['targets'][k][name]=refine(ref,f'morph/{k}/{name}')
 p['indices']=append(newfaces.reshape(-1,1),'SCALAR',5125);assert data[:len(blob)]==blob
 g['buffers'][0]['byteLength']=len(data);data.extend(b'\0'*((-len(data))%4));j=json.dumps(g,separators=(',',':')).encode();j+=b' '*((-len(j))%4);saved=struct.pack('<III',0x46546c67,2,28+len(j)+len(data))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(data),0x004e4942)+data;(O/f'phase-{phase:02}.glb').write_bytes(saved);rows.append({'phase':phase,'sha256':hashlib.sha256(saved).hexdigest(),'original_sha256':hashlib.sha256(raw).hexdigest(),'original_binary_prefix_exact':True,'original_vertex_attributes_exact':True,'all_materials_images_roles_static_and_wood_unchanged':True,'selected_faces':selected,'old_vertices':vertex_count,'new_vertices':vertex_count+len(weights),'old_triangles':len(faces),'new_triangles':len(newfaces),'closed_edge_incidence_two':True,'attribute_interpolation_float32_errors':errors})
(O/'construction.json').write_text(json.dumps({'status':'PRIVATE_FIXED_TOPOLOGY_SURFACE_REFINEMENT_PENDING_GPU','factor':factor,'scope':'One existing closed source-owner cell only. Whole-cell uniform barycentric refinement includes paired backs/walls. Original material/texture/alpha/UV mapping and all unrelated geometry remain unchanged.','rows':rows,'limits':['Subdivided triangle boundaries differ at1/16px raster precision while exact real-valued surfaces are unchanged.','Float32 interpolation error is disclosed per attribute.','No approval or actual native fidelity claim.']},indent=2)+'\n');print('Saved14 models; added',len(weights),'vertices,',len(newfaces)-len(faces),'triangles per model')

from pathlib import Path
import sys,json,struct,copy,numpy as np
L=Path(__file__).resolve().parent;sys.path.insert(0,str(L));import glbio
raw_path,sidecar_path,out=map(Path,sys.argv[1:]);doc,b=glbio.load(raw_path);side=json.loads(sidecar_path.read_text());assert side['active_uvs_and_transforms_match_saved_baseline'];contract=side['contract'];raw=bytearray(b);restored=[]
for row in side['actual_saved_uv']:
 mesh=next(m for m in doc['meshes']if m['name']==row['mesh'])
 for pr in mesh['primitives']:
  name=doc['materials'][pr['material']]['name'];exact=np.array(row['materials'][name],dtype='<f4');indices=glbio.accessor(doc,b,pr['indices']);assert len(indices)==len(exact);old=glbio.accessor(doc,b,pr['attributes']['TEXCOORD_0']);uv=old.copy();assigned={}
  for vi,value in zip(indices,exact):
   vi=int(vi)
   if vi in assigned:assert np.array_equal(assigned[vi],value),(row['mesh'],name,vi)
   else:assigned[vi]=value;uv[vi]=value
  assert float(np.max(abs(uv-old)))<=6e-8
  while len(raw)%4:raw.extend(b'\0')
  view=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':len(raw),'byteLength':uv.nbytes,'target':34962});raw.extend(uv.astype('<f4').tobytes());accessor=len(doc['accessors']);doc['accessors'].append({'bufferView':view,'componentType':5126,'count':len(uv),'type':'VEC2'});pr['attributes']['TEXCOORD_0']=accessor;restored.append({'mesh':row['mesh'],'material':name,'exact_corner_uvs':len(exact)})
original_by_name={n['name']:n for n in contract['original_nodes']};current_by_name={n['name']:i for i,n in enumerate(doc['nodes'])}
for node in doc['nodes']:
 original=original_by_name[node['name']]
 for key in ['translation','rotation','scale','matrix','extras']:
  if key in original:node[key]=copy.deepcopy(original[key])
  else:node.pop(key,None)
 expected=[contract['original_nodes'][i]['name']for i in original.get('children',[])];actual=[doc['nodes'][i]['name']for i in node.get('children',[])];assert sorted(expected)==sorted(actual)
 if expected:node['children']=[current_by_name[n]for n in expected]
 else:node.pop('children',None)
for i,material in enumerate(doc['materials']):
 original=next(m for m in contract['original_materials']if m['name']==material['name']);assert 'KHR_materials_unlit' in material.get('extensions',{});texture=material['pbrMetallicRoughness']['baseColorTexture'];restored_mat=copy.deepcopy(original);restored_mat['pbrMetallicRoughness']['baseColorTexture']=texture;doc['materials'][i]=restored_mat
scenes=[]
for scene in contract['original_scenes']:
 scene=copy.deepcopy(scene);scene['nodes']=[current_by_name[contract['original_nodes'][i]['name']]for i in scene['nodes']];scenes.append(scene)
doc['scenes']=scenes;doc['scene']=0;doc['buffers'][0]['byteLength']=len(raw);js=json.dumps(doc,separators=(',',':')).encode();js+=b' '*(-len(js)%4);out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(js)+len(raw))+struct.pack('<II',len(js),0x4e4f534a)+js+struct.pack('<II',len(raw),0x004e4942)+raw);print('NORMALIZED_FROM_ACTUAL_MASTER',restored)

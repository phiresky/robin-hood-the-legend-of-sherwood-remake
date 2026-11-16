"""Reposition inferred crown depth without changing its native projection or wood."""
import argparse,hashlib,json,math,re,struct
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);p.add_argument('--distance',type=float,required=True);a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=bytearray(raw[28+n:]);s=math.sin(math.radians(35));c=math.cos(math.radians(35));native_delta=np.array([0,-c*a.distance,s*a.distance]);gltf_delta=np.array([0,s*a.distance,c*a.distance]);records=[]
def move(pr,delta,label):
 ac=d['accessors'][pr['attributes']['POSITION']];bv=d['bufferViews'][ac['bufferView']];v=np.ndarray((ac['count'],3),dtype='<f4',buffer=blob,offset=bv.get('byteOffset',0)+ac.get('byteOffset',0),strides=(bv.get('byteStride',12),4)).copy();v=(v+delta).astype('<f4');blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(v.tobytes());bi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':v.nbytes});ai=len(d['accessors']);d['accessors'].append({'bufferView':bi,'componentType':5126,'count':len(v),'type':'VEC3','min':v.min(0).tolist(),'max':v.max(0).tolist()});pr['attributes']['POSITION']=ai;records.append({'node':label,'vertices':len(v),'translation':delta.tolist()})
for nd in d['nodes']:
 name=nd.get('name','')
 if name.startswith('Static physical Tree18 static gold lobe')or re.fullmatch(r'tree18-source-phase-\d\d-lobe-\d\d',name):
  for pr in d['meshes'][nd['mesh']]['primitives']:move(pr,native_delta,name)
 elif name=='coherent-inferred-interior-UNKNOWN':
  for pr in d['meshes'][nd['mesh']]['primitives']:
   if d['materials'][pr['material']]['name']=='Tree18 local leaf clusters UNKNOWN':move(pr,gltf_delta,name)
assert len(records)==241,len(records)
d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);out=a.output/'model.glb';out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);(a.output/'receipt.json').write_text(json.dumps({'status':'PRIVATE_CANOPY_PLACEMENT_REQUIRES_NATIVE_AND_CONTACT_GUARDS','input_sha256':hashlib.sha256(raw).hexdigest(),'model_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'native_ray_distance':a.distance,'native_translation':native_delta.tolist(),'changed':records,'wood_unchanged':True,'retained_terminal_contact_leaf_geometry_unchanged':True,'images_uv_materials_animations_unchanged':True,'limits':['New inferred depth placement requires explicit geometry approval.','Retained leaf-terminal contact alone does not establish shifted crown connectivity.','Native pixel and foreign bank depth guards still required.']},indent=2)+'\n');print(out)

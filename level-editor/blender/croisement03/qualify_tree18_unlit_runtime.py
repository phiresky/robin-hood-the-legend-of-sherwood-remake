"""Preserve emissive RGB and coverage in the supported unlit ownership format."""
import argparse,copy,hashlib,io,json,shutil,struct
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('output',type=Path);a=p.parse_args();assert not a.output.exists();assert shutil.disk_usage(a.output.parent).free>=10*1024**3;raw=a.input.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);original=copy.deepcopy(d);binary=bytearray(raw[28+n:28+n+d['buffers'][0]['byteLength']]);prefix=bytes(binary);sha=lambda x:hashlib.sha256(x).hexdigest()
def append(data):
 binary.extend(b'\0'*((-len(binary))%4));v=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':len(data)});binary.extend(data);return v
def image_at(texture):
 im=d['images'][d['textures'][texture]['source']];v=d['bufferViews'][im['bufferView']];return np.asarray(Image.open(io.BytesIO(binary[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGBA')).copy()
def descendants(i):
 result={i}
 for c in d['nodes'][i].get('children',[]):result|=descendants(c)
 return result
nodes=set().union(*(descendants(i)for i in d['scenes'][0]['nodes']));meshes={d['nodes'][i]['mesh']for i in nodes if'mesh'in d['nodes'][i]};materials={p['material']for i in meshes for p in d['meshes'][i]['primitives']};owners={};rows=[]
for i in sorted(materials):
 m=d['materials'][i];old=copy.deepcopy(m);pbr=m['pbrMetallicRoughness'];assert pbr.get('baseColorFactor')==[0,0,0,1];assert m['emissiveFactor']==[1,1,1];assert m.get('doubleSided',False)==False;rgbref=m['emissiveTexture'];rgb=image_at(rgbref['index']);known='baseColorTexture'in pbr
 if known:
  assert m['alphaMode']=='MASK'and m['alphaCutoff']==.5;alpha_ref=pbr['baseColorTexture'];assert alpha_ref.get('texCoord',0)==rgbref.get('texCoord',0);assert d['textures'][alpha_ref['index']].get('sampler')==d['textures'][rgbref['index']].get('sampler');alpha=image_at(alpha_ref['index']);assert rgb.shape==alpha.shape;combined=rgb.copy();combined[:,:,3]=alpha[:,:,3];stream=io.BytesIO();Image.fromarray(combined).save(stream,format='PNG');image_id=len(d['images']);d['images'].append({'bufferView':append(stream.getvalue()),'mimeType':'image/png','name':m['name']+' exact RGB and physical alpha'});texture_id=len(d['textures']);d['textures'].append({'source':image_id,**({'sampler':d['textures'][rgbref['index']]['sampler']}if'sampler'in d['textures'][rgbref['index']]else{})});base_ref={**rgbref,'index':texture_id};assert np.array_equal(combined[:,:,:3],rgb[:,:,:3])and np.array_equal(combined[:,:,3],alpha[:,:,3])
 else:
  assert m.get('alphaMode','OPAQUE')=='OPAQUE'and np.all(rgb[:,:,3]==255);combined=rgb;base_ref=copy.deepcopy(rgbref)
 owners[i]=known;m['extensions']={'KHR_materials_unlit':{}};m.pop('emissiveTexture',None);m.pop('emissiveFactor',None);m['pbrMetallicRoughness']={'baseColorFactor':[1,1,1,1],'baseColorTexture':base_ref,'metallicFactor':0,'roughnessFactor':1};m['alphaMode']='MASK';m['alphaCutoff']=.5;m['extras']={**m.get('extras',{}),'foliage_physical_opacity':True,'opacity_semantics':'physical-coverage','source_ownership_semantics':'separate-mask','source_ownership_channel':'vertex-color-r','foliage_card_sides':'paired-one-sided','runtime_appearance_equivalent_unlit':True};rows.append({'material':i,'known':known,'rgb_sha256':sha(rgb[:,:,:3].tobytes()),'physical_alpha_sha256':sha(combined[:,:,3].tobytes()),'uv_channel':base_ref.get('texCoord',0),'rgb_changed':False,'physical_alpha_changed':False})
colors={}
for i in meshes:
 for primitive in d['meshes'][i]['primitives']:
  assert'COLOR_0'not in primitive['attributes'];count=d['accessors'][primitive['attributes']['POSITION']]['count'];known=owners[primitive['material']];key=(count,known)
  if key not in colors:
   values=np.tile(np.array([255,255,255,255]if known else[0,0,0,255],dtype=np.uint8),(count,1));accessor=len(d['accessors']);d['accessors'].append({'bufferView':append(values.tobytes()),'componentType':5121,'count':count,'type':'VEC4','normalized':True});colors[key]=accessor
  primitive['attributes']['COLOR_0']=colors[key]
d['extensionsUsed']=list(dict.fromkeys(d.get('extensionsUsed',[])+['KHR_materials_unlit']));d['buffers'][0]['byteLength']=len(binary);assert bytes(binary[:len(prefix)])==prefix;assert d['nodes']==original['nodes']and d['animations']==original['animations'];text=json.dumps(d,separators=(',',':')).encode();text+=b' '*((-len(text))%4);binary.extend(b'\0'*((-len(binary))%4));glb=struct.pack('<III',0x46546c67,2,28+len(text)+len(binary))+struct.pack('<II',len(text),0x4e4f534a)+text+struct.pack('<II',len(binary),0x004e4942)+binary;a.output.mkdir();(a.output/'model.glb').write_bytes(glb);report={'status':'CPU_EQUIVALENT_RGBA_RUNTIME_FORMAT_REQUIRES_LOADER_AND_GPU_CHECK','input_sha256':sha(raw),'output_sha256':sha(glb),'original_binary_prefix_sha256':sha(prefix),'original_binary_preserved':True,'nodes_and_animation_unchanged':True,'mesh_primitives':sum(len(d['meshes'][i]['primitives'])for i in meshes),'known_materials':sum(owners.values()),'unknown_materials':len(owners)-sum(owners.values()),'materials':rows,'physical_alpha_unchanged':True,'source_ownership':'COLOR_0 RGB1 on source fronts; RGB0 on inferred backs; alpha1 on all vertices. Qualified hook removes provenance tint.','limits':['Unlit conversion removes zero-base reflected term while retaining exact emitted RGB and physical alpha.','Saved pixels and runtime source toggle must be checked before integration.']};(a.output/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print({k:v for k,v in report.items()if k not in ['materials','limits']})

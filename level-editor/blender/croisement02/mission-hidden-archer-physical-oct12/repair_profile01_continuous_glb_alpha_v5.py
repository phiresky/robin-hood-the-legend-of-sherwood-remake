"""Export explicit glTF alpha materials without changing the saved mesh or UVs."""
from pathlib import Path
import json,struct,hashlib,io
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/continuous-volumes-v5'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
for phase in ['initial','transition-0','transition-1','applied']:
 base=B/phase/'material-diagnostic-v5';p=base/'model.glb';raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);binary=raw[28+n:];before=json.dumps({k:d.get(k)for k in ['meshes','accessors','nodes','scenes']},sort_keys=True)
 assert len(d['materials'])==2 and len(d['images'])==1
 known=Image.open(base/'known-source.png').convert('RGBA');mask=Image.new('RGBA',known.size,(255,255,255,255));mask.putalpha(known.getchannel('A'));stream=io.BytesIO();mask.save(stream,format='PNG');png=stream.getvalue();binary+=b'\0'*((-len(binary))%4);offset=len(binary);binary+=png;view=len(d['bufferViews']);d['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=len(png)));d['images'].append(dict(bufferView=view,mimeType='image/png',name='Exact source alpha only'));texture=len(d['textures']);d['textures'].append(dict(sampler=d['textures'][0].get('sampler',0),source=1));d['materials']=[dict(name='Exact native source projection',alphaMode='MASK',alphaCutoff=.5,doubleSided=True,pbrMetallicRoughness=dict(baseColorFactor=[1,1,1,1],baseColorTexture=dict(index=0),metallicFactor=0,roughnessFactor=1),extensions={'KHR_materials_unlit':{}}),dict(name='Unknown gray rear with exact source alpha',alphaMode='MASK',alphaCutoff=.5,doubleSided=True,pbrMetallicRoughness=dict(baseColorFactor=[.42,.42,.42,1],baseColorTexture=dict(index=texture),metallicFactor=0,roughnessFactor=1))]
 d['extensionsUsed']=sorted(set(d.get('extensionsUsed',[]))|{'KHR_materials_unlit'});d['buffers'][0]['byteLength']=len(binary);assert before==json.dumps({k:d.get(k)for k in ['meshes','accessors','nodes','scenes']},sort_keys=True)
 encoded=json.dumps(d,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4);out=base/'model-explicit-alpha.glb';out.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(binary))+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary)
 rows.append(dict(phase=phase,raw_sha256=sha(p),corrected_sha256=sha(out),source_image_sha256=sha(base/'known-source.png'),geometry_uv_nodes_unchanged=True,original_binary_prefix_unchanged=True))
(B/'explicit-alpha-glb-repair-v1.json').write_text(json.dumps(dict(status='MATERIAL_CORRECTION_REQUIRES_GPU_REVIEW',rows=rows,limits=['Saved Blender views do not establish corrected GLB renderer equivalence.','No canonical publication or geometry approval.']),indent=2)+'\n')

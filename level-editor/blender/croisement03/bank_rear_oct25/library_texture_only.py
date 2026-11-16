"""Replace only inferred atlas bytes; retain exact installed GLB geometry/hierarchy."""
from pathlib import Path
import json,struct,hashlib,copy
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'bank052-rear-correction-oct25-v3';P=B/'bank-publication-bank-oct24-v1/stage/3d-assets/croisement03/croisement03-group-052/model.glb';sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
D=O/'library-shaped'
if D.exists():D.rename(O/'library-shaped-retriangulated-rejected')
D.mkdir();raw=P.read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);old=copy.deepcopy(doc);bl=struct.unpack_from('<I',raw,20+n)[0];binary=raw[28+n:28+n+bl];assert len(doc['buffers'])==1 and 'uri' not in doc['buffers'][0]
mi=next(i for i,m in enumerate(doc['materials']) if m.get('name','').startswith('Inferred bank'));ti=doc['materials'][mi]['pbrMetallicRoughness']['baseColorTexture']['index'];ii=doc['textures'][ti]['source'];png=(O/'candidate/inferred-stone.png').read_bytes();off=(len(binary)+3)//4*4;newbin=binary+b'\0'*(off-len(binary))+png;newbin+=b'\0'*(-len(newbin)%4);bv=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':len(png)});doc['images'][ii]['bufferView']=bv;doc['buffers'][0]['byteLength']=len(newbin)
for k in ['meshes','accessors','nodes','scenes','materials','textures','samplers']:assert doc[k]==old[k],k
assert newbin[:len(binary)]==binary
j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*(-len(j)%4);data=struct.pack('<4sII',b'glTF',2,28+len(j)+len(newbin))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(newbin),0x004e4942)+newbin;(D/'model.glb').write_bytes(data)
r={'status':'TEXTURE_ONLY_LIBRARY_CANDIDATE_NOT_INSTALLED','baseline_sha256':sha(P),'model_sha256':sha(D/'model.glb'),'inferred_texture_sha256':sha(O/'candidate/inferred-stone.png'),'inferred_image_index':ii,'all_original_binary_bytes_preserved':True,'mesh_accessors_nodes_materials_samplers_identical':True,'only_changes':'Append PNG+bufferView; repoint inferred image; update buffer length. No geometry reexport.','rejected':'library-shaped-retriangulated-rejected uses generic Blender triangulation and must not be installed.'};(D/'texture-only-report.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))

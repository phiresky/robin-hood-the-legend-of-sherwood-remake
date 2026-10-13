"""Add source-surveyed approach translation without touching pinned mesh or texture payloads."""
import hashlib,json,math,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
LIB=ROOT/'level-editor/library'
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['initial'][0]
 raw=(LIB/binding['model']).read_bytes();assert sha(raw)==binding['model_sha256'];jn=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+jn]);binary=bytearray(raw[28+jn:]);old_length=doc['buffers'][0]['byteLength'];assert not doc.get('animations')and len(doc['buffers'])==1 and len(doc['scenes'])==1
 proposal_path=BASE/'south-cart/approach-pose-proposal.json';proposal=json.loads(proposal_path.read_text());samples=proposal['samples'];assert [s['tick']for s in samples]==list(range(61))
 preserved={k:doc.get(k)for k in ['meshes','materials','images','textures','samplers']};preserved_sha=sha(json.dumps(preserved,sort_keys=True).encode())
 scene=doc['scenes'][doc.get('scene',0)];root=len(doc['nodes']);doc['nodes'].append({'name':'Private source-surveyed cart approach','children':scene['nodes']});scene['nodes']=[root]
 def append(values,width,kind):
  while len(binary)%4:binary.append(0)
  start=len(binary);flat=[v for row in values for v in row];binary.extend(struct.pack('<'+'f'*len(flat),*flat));view=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':start,'byteLength':len(flat)*4});idx=len(doc['accessors']);a={'bufferView':view,'componentType':5126,'count':len(values),'type':kind}
  if width==1:a.update(min=[min(flat)],max=[max(flat)])
  doc['accessors'].append(a);return idx
 times=append([[s['tick']/25]for s in samples],1,'SCALAR');positions=append([[s['translation_blender'][0],0,-s['translation_blender'][1]]for s in samples],3,'VEC3')
 doc['animations']=[{'name':'Private source-surveyed cart approach','samplers':[{'input':times,'output':positions,'interpolation':'LINEAR'}],'channels':[{'sampler':0,'target':{'node':root,'path':'translation'}}]}];doc['buffers'][0]['byteLength']=len(binary)
 encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4);result=struct.pack('<4sII',b'glTF',2,12+8+len(encoded)+8+len(binary))+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary
 assert bytes(binary[:old_length])==raw[28+jn:28+jn+old_length]
 assert sha(json.dumps({k:doc.get(k)for k in preserved},sort_keys=True).encode())==preserved_sha
 dest=BASE/'south-cart/approach-glb-prototype-v1';dest.mkdir(exist_ok=True);(dest/'candidate.glb').write_bytes(result)
 (dest/'manifest.json').write_text(json.dumps({'status':'PRIVATE APPROACH CLIP ONLY; incomplete cart sequence','model_sha256':sha(result),'source_model_sha256':binding['model_sha256'],'pose_proposal_sha256':sha(proposal_path.read_bytes()),'source_payload_prefix_bytes':old_length,'mesh_material_image_schema_sha256':preserved_sha,'source_mesh_texture_bytes_unchanged':True,'clip':'Private source-surveyed cart approach','ticks':[0,60],'position':binding['position'],'limits':proposal['not_inferred']+['No breakup or independent target handoff','No phase texture bake or approval','Horizontal world depth is inferred from source screen translation']},indent=2)+'\n');print(dest/'candidate.glb',sha(result))
if __name__=='__main__':main()

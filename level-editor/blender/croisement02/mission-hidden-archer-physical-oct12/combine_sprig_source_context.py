"""Package closed foliage and unchanged retained context with explicit source roles."""
from pathlib import Path
import copy,json,struct,hashlib,sys
import numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02'/sys.argv[1];OUT=BASE/'combined-source-context-v1';OUT.mkdir(exist_ok=False)
class Assembly:
 def __init__(self):
  self.d=dict(asset=dict(version='2.0',generator='Private physical foliage and source-role proof'),scene=0,scenes=[dict(nodes=[])],nodes=[],meshes=[],materials=[],textures=[],images=[],samplers=[],accessors=[],bufferViews=[],buffers=[{}],animations=[dict(name='Canopy temporal source proof',samplers=[],channels=[])])
  self.binary=bytearray();self.blobs={};self.roles=[];self.audit=[]
 def add(self,source,raw,nodes,roles,label):
  maps={kind:{}for kind in ['accessors','bufferViews','materials','textures','images','samplers','meshes','nodes']};out=self.d
  def view(index):
   if index in maps['bufferViews']:return maps['bufferViews'][index]
   old=source['bufferViews'][index];data=raw[old.get('byteOffset',0):old.get('byteOffset',0)+old['byteLength']];meta={k:v for k,v in old.items()if k not in ['buffer','byteOffset']};key=(hashlib.sha256(data).hexdigest(),json.dumps(meta,sort_keys=True))
   if key not in self.blobs:
    self.binary.extend(b'\0'*((-len(self.binary))%4));item=copy.deepcopy(meta);item.update(buffer=0,byteOffset=len(self.binary));self.binary.extend(data);self.blobs[key]=len(out['bufferViews']);out['bufferViews'].append(item)
   maps['bufferViews'][index]=self.blobs[key];return self.blobs[key]
  def accessor(index):
   if index not in maps['accessors']:
    item=copy.deepcopy(source['accessors'][index]);assert 'sparse'not in item;item['bufferView']=view(item['bufferView']);maps['accessors'][index]=len(out['accessors']);out['accessors'].append(item)
   return maps['accessors'][index]
  def sampler(index):
   if index not in maps['samplers']:maps['samplers'][index]=len(out['samplers']);out['samplers'].append(copy.deepcopy(source['samplers'][index]))
   return maps['samplers'][index]
  def texture(index):
   if index not in maps['textures']:
    item=copy.deepcopy(source['textures'][index]);ii=item['source']
    if ii not in maps['images']:
     im=copy.deepcopy(source['images'][ii]);assert 'uri'not in im;im['bufferView']=view(im['bufferView']);maps['images'][ii]=len(out['images']);out['images'].append(im)
    item['source']=maps['images'][ii]
    if 'sampler'in item:item['sampler']=sampler(item['sampler'])
    maps['textures'][index]=len(out['textures']);out['textures'].append(item)
   return maps['textures'][index]
  def material(index):
   if index not in maps['materials']:
    item=copy.deepcopy(source['materials'][index])
    def walk(value):
     if isinstance(value,dict):
      for k,v in value.items():
       if k.endswith('Texture')and isinstance(v,dict)and'index'in v:v['index']=texture(v['index'])
       else:walk(v)
     elif isinstance(value,list):
      for v in value:walk(v)
    walk(item);maps['materials'][index]=len(out['materials']);out['materials'].append(item)
   return maps['materials'][index]
  for ni,role in zip(nodes,roles):
   node=copy.deepcopy(source['nodes'][ni]);assert 'children'not in node and'skin'not in node;mi=node['mesh']
   if mi not in maps['meshes']:
    mesh=copy.deepcopy(source['meshes'][mi])
    for p in mesh['primitives']:
     p['attributes']={k:accessor(v)for k,v in p['attributes'].items()}
     if 'indices'in p:p['indices']=accessor(p['indices'])
     p['material']=material(p['material'])
     for target in p.get('targets',[]):
      for k,v in target.items():target[k]=accessor(v)
    maps['meshes'][mi]=len(out['meshes']);out['meshes'].append(mesh)
   node['mesh']=maps['meshes'][mi];newnode=len(out['nodes']);maps['nodes'][ni]=newnode;out['nodes'].append(node);out['scenes'][0]['nodes'].append(newnode);self.roles.append(dict(node=newnode,role=role));self.audit.append(dict(label=label,original_node=ni,saved_node=newnode))
  for animation in source.get('animations',[]):
   for channel in animation['channels']:
    ni=channel['target']['node']
    if ni not in maps['nodes']:continue
    sam=copy.deepcopy(animation['samplers'][channel['sampler']]);sam['input']=accessor(sam['input']);sam['output']=accessor(sam['output']);newchannel=copy.deepcopy(channel);newchannel['target']['node']=maps['nodes'][ni];newchannel['sampler']=len(out['animations'][0]['samplers']);out['animations'][0]['samplers'].append(sam);out['animations'][0]['channels'].append(newchannel)
  for field in ['extensionsUsed','extensionsRequired']:
   if field in source:out[field]=sorted(set(out.get(field,[]))|set(source[field]))
  # Prove complete retained accessor bytes and shape after index remapping.
  for old,new in maps['accessors'].items():assert np.array_equal(arr(source,raw,old),arr(out,self.binary,new))
 def save(self,path):
  self.binary.extend(b'\0'*((-len(self.binary))%4));self.d['buffers'][0]['byteLength']=len(self.binary);payload=json.dumps(self.d,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);path.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(self.binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(self.binary),0x004e4942)+self.binary)
rows=[];context=BASE/'parent-context-v5';context_bytes=(context/'shared.bin').read_bytes();construction=json.loads((BASE/'construction.json').read_text());context_report=json.loads((context/'report.json').read_text());assert sha(context/'shared.bin')==context_report['shared_buffer_sha256']
for frame in range(14):
 model=BASE/f'frame-{frame:02}.glb';assert sha(model)==construction['frames'][frame]['sha256'];d,b=load(model);context_path=context/f'frame-{frame:02}.gltf';assert sha(context_path)==context_report['frames'][frame]['sha256'];c=json.loads(context_path.read_text());a=Assembly();a.add(d,b,[0,1],['source-owner','static-receiver'],'reconstructed');a.add(c,context_bytes,[0,1,2,3],['source-owner','static-receiver','static-receiver','static-receiver'],'retained');out=OUT/f'frame-{frame:02}.glb';a.save(out);manifest=OUT/f'components-{frame:02}.json';manifest.write_text(json.dumps(dict(version=1,model_sha256=sha(out),owner=dict(kind='map-animation',index=5),components=a.roles),indent=2)+'\n');rows.append(dict(frame=frame,clip_time=construction['frames'][frame]['clip_time'],model=dict(path=str(out),sha256=sha(out)),components=dict(path=str(manifest),sha256=sha(manifest)),node_provenance=a.audit,bytes=out.stat().st_size));print(frame,out.stat().st_size,flush=True)
(OUT/'report.json').write_text(json.dumps(dict(status='COMBINED_EMBEDDED_MODELS_REQUIRE_ACTUAL_CAPTURE',frames=rows,retained_crown_role='source-owner',duplicate_old_outside_node_omitted=True,all_accessor_arrays_exact=True,limits=['Isolated source-owner includes legitimately hidden retained surfaces; isolated alpha is not visible ownership.','Full-scene first-hit color/depth/role must be checked against independent native source.','Geometry and inferred texture still require review; no canonical/native qualification.']),indent=2)+'\n')

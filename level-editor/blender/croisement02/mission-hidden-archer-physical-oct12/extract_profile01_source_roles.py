"""Extract immutable Tree00 source components for diagnostic source-role attribution."""
from pathlib import Path
import copy,json,struct,numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';OUT=BASE/'profile01-current-input-v1/source-role-components-v1';OUT.mkdir(exist_ok=False)
source=BASE/'full-parent-attachment-context-v1/untouched-full-parent.glb';d,b=load(source);before=sha(source);extra={};transforms={}
def walk(i,parent):
 transforms[i]=parent@matrix(d['nodes'][i])
 for child in d['nodes'][i].get('children',[]):walk(child,transforms[i])
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
assert [d['nodes'][n]['mesh']for n in [0,1,3]]==[0,1,2]
out={k:copy.deepcopy(d[k]) for k in ['asset','extensionsUsed','extensionsRequired'] if k in d};out.update(scene=0,scenes=[{'nodes':[0,1,2]}],nodes=[],meshes=[copy.deepcopy(d['meshes'][i]) for i in [0,1,2]])
for ni,old in enumerate([0,1,3]):out['nodes'].append(dict(name=d['nodes'][old]['name'],mesh=ni,matrix=transforms[old].T.ravel().tolist()))
oldchannel=next(c for c in d['animations'][0]['channels'] if c['target']['node']==0);sampler=copy.deepcopy(d['animations'][0]['samplers'][oldchannel['sampler']]);out['animations']=[dict(name=d['animations'][0]['name'],samplers=[sampler],channels=[dict(sampler=0,target=dict(node=0,path='weights'))])]
accessors=set();materials=set()
for mesh in out['meshes']:
 for p in mesh['primitives']:
  accessors.update(p['attributes'].values());accessors.add(p['indices']);materials.add(p['material'])
  for target in p.get('targets',[]):accessors.update(target.values())
accessors.update([sampler['input'],sampler['output']]);am={old:i for i,old in enumerate(sorted(accessors))};mm={old:i for i,old in enumerate(sorted(materials))};out['accessors']=[copy.deepcopy(d['accessors'][i]) for i in sorted(accessors)];out['materials']=[copy.deepcopy(d['materials'][i]) for i in sorted(materials)]
for mesh in out['meshes']:
 for p in mesh['primitives']:
  p['attributes']={k:am[v] for k,v in p['attributes'].items()};p['indices']=am[p['indices']];p['material']=mm[p['material']]
  for target in p.get('targets',[]):
   for k in target:target[k]=am[target[k]]
sampler['input']=am[sampler['input']];sampler['output']=am[sampler['output']]
infos=[]
def texture_infos(value):
 if isinstance(value,dict):
  for k,v in value.items():
   if k.endswith('Texture') and isinstance(v,dict) and 'index' in v:infos.append(v)
   else:texture_infos(v)
 elif isinstance(value,list):
  for v in value:texture_infos(v)
texture_infos(out['materials']);tx=sorted({v['index'] for v in infos});tm={old:i for i,old in enumerate(tx)};out['textures']=[copy.deepcopy(d['textures'][i]) for i in tx]
for v in infos:v['index']=tm[v['index']]
ims=sorted({v['source'] for v in out['textures']});immap={old:i for i,old in enumerate(ims)};out['images']=[copy.deepcopy(d['images'][i]) for i in ims];out['samplers']=copy.deepcopy(d.get('samplers',[]))
for v in out['textures']:v['source']=immap[v['source']]
views=sorted({v['bufferView'] for v in out['accessors']}|{v['bufferView'] for v in out['images']});vm={old:i for i,old in enumerate(views)};out['bufferViews']=[];binary=bytearray()
for old in views:
 v=copy.deepcopy(d['bufferViews'][old]);raw=extra[old] if old in extra else b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']];binary.extend(b'\0'*((-len(binary))%4));v.update(buffer=0,byteOffset=len(binary));binary.extend(raw);out['bufferViews'].append(v)
for v in out['accessors']+out['images']:v['bufferView']=vm[v['bufferView']]
binary.extend(b'\0'*((-len(binary))%4));out['buffers']=[dict(byteLength=len(binary))];payload=json.dumps(out,separators=(',',':')).encode();payload+=b' '*((-len(payload))%4);target=OUT/'tree00-source-components.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(payload)+len(binary))+struct.pack('<II',len(payload),0x4e4f534a)+payload+struct.pack('<II',len(binary),0x004e4942)+binary);assert sha(source)==before
saved,sb=load(target)
for newnode,oldnode in enumerate([0,1,3]):
 assert np.allclose(matrix(saved['nodes'][newnode]),transforms[oldnode],rtol=0,atol=0)
 for oldp,newp in zip(d['meshes'][d['nodes'][oldnode]['mesh']]['primitives'],saved['meshes'][newnode]['primitives']):
  for name,ai in oldp['attributes'].items():assert np.array_equal(arr(d,b,ai),arr(saved,sb,newp['attributes'][name]))
  assert np.array_equal(arr(d,b,oldp['indices']),arr(saved,sb,newp['indices']))
  for a,c in zip(oldp.get('targets',[]),newp.get('targets',[])):
   for name,ai in a.items():assert np.array_equal(arr(d,b,ai),arr(saved,sb,c[name]))
manifest=dict(version=1,model_sha256=sha(target),owner=dict(kind='map-animation',index=5),components=[dict(node=0,role='source-owner'),dict(node=1,role='static-receiver'),dict(node=2,role='static-receiver')])
(OUT/'components.json').write_text(json.dumps(manifest,indent=2)+'\n')
(OUT/'report.json').write_text(json.dumps(dict(status='EXACT_GEOMETRY_SOURCE_ROLE_EXTRACTION_DIAGNOSTIC_ONLY',source_sha256=before,output_sha256=sha(target),node_remap=[dict(original_node=o,saved_node=n)for n,o in enumerate([0,1,3])],limits=['Source-role labels partition existing crown and wood; they do not independently prove every native pixel contributor.','No geometry repair, native composition or runtime integration approval.','Original full parent and canonical Tree00 unchanged.']),indent=2)+'\n');print(target,sha(target))

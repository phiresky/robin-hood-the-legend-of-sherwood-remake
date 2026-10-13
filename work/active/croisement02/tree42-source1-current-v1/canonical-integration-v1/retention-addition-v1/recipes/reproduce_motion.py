"""Pack complete approved phase appearances with exact embedded payload deduplication."""
from pathlib import Path
import copy,hashlib,json,struct
import argparse
p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);args=p.parse_args()
B=Path(__file__).resolve().parent.parent;O=args.output.resolve();O.mkdir(exist_ok=False)
def sha(b):return hashlib.sha256(b).hexdigest()
out={'asset':{'version':'2.0'},'scene':0,'scenes':[{'nodes':[]}],'nodes':[],'meshes':[],'materials':[],'textures':[],'samplers':[],'images':[],'accessors':[],'bufferViews':[]};data=bytearray();cache={};pins={};rows=[]
def view(v,blob):
 meta={k:copy.deepcopy(x)for k,x in v.items()if k not in ('buffer','byteOffset')};raw=blob[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']];key=(json.dumps(meta,sort_keys=True),sha(raw))
 if key not in cache:
  data.extend(b'\0'*(-len(data)%4));cache[key]=len(out['bufferViews']);out['bufferViews'].append(dict(meta,buffer=0,byteOffset=len(data)));data.extend(raw)
 return cache[key]
for phase in range(14):
 p=B/f'coherent-owner-body-v27/phase-{phase:02}.glb';raw=p.read_bytes();pins[str(p)]=sha(raw);n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];out['extensionsUsed']=g.get('extensionsUsed',[]);out['extensionsRequired']=g.get('extensionsRequired',[]);offsets={k:len(out[k])for k in ['nodes','meshes','materials','textures','samplers','images','accessors']}
 for a in g['accessors']:
  a=copy.deepcopy(a);assert 'sparse'not in a;a['bufferView']=view(g['bufferViews'][a['bufferView']],blob);out['accessors'].append(a)
 for im in g['images']:
  im=copy.deepcopy(im);assert 'uri'not in im;im['bufferView']=view(g['bufferViews'][im['bufferView']],blob);out['images'].append(im)
 out['samplers'].extend(copy.deepcopy(g['samplers']))
 for t in g['textures']:
  t=copy.deepcopy(t);t['source']+=offsets['images'];t['sampler']+=offsets['samplers'];out['textures'].append(t)
 def texture_refs(obj):
  if isinstance(obj,dict):
   for k,v in obj.items():
    if k.endswith('Texture') and isinstance(v,dict)and 'index'in v:v['index']+=offsets['textures']
    else:texture_refs(v)
  elif isinstance(obj,list):
   for v in obj:texture_refs(v)
 for m in g['materials']:
  m=copy.deepcopy(m);texture_refs(m);out['materials'].append(m)
 for m in g['meshes']:
  m=copy.deepcopy(m)
  for pr in m['primitives']:
   pr['attributes']={k:v+offsets['accessors']for k,v in pr['attributes'].items()}
   if 'indices'in pr:pr['indices']+=offsets['accessors']
   if 'material'in pr:pr['material']+=offsets['materials']
   if 'targets'in pr:pr['targets']=[{k:v+offsets['accessors']for k,v in t.items()}for t in pr['targets']]
  # Freeze each approved morph pose, retaining original float payloads.
  if 'weights'in m:m['weights']=[int(i==phase-1)for i in range(len(m['weights']))]
  out['meshes'].append(m)
 for node in g['nodes']:
  node=copy.deepcopy(node);node['name']=f'phase{phase:02}_'+node.get('name','node')
  if 'mesh'in node:node['mesh']+=offsets['meshes']
  if 'children'in node:node['children']=[i+offsets['nodes']for i in node['children']]
  if 'weights'in node:node['weights']=[int(i==phase-1)for i in range(len(node['weights']))]
  out['nodes'].append(node)
 root=len(out['nodes']);out['nodes'].append({'name':f'Tree42_phase_{phase:02}','children':[i+offsets['nodes']for i in g['scenes'][g.get('scene',0)]['nodes']],'scale':[int(phase==0)]*3,'extras':{'native_phase_index':phase,'native_source_owner':'map-animation:1'}});out['scenes'][0]['nodes'].append(root);rows.append({'phase':phase,'node':root,'source_sha256':sha(raw)})
def floats(vals,kind):
 raw=struct.pack('<'+'f'*sum(map(len,vals)),*(x for row in vals for x in row));vi=view({'byteLength':len(raw)},raw);out['accessors'].append({'bufferView':vi,'componentType':5126,'count':len(vals),'type':kind});return len(out['accessors'])-1
frames=json.loads((B/'capture/request.json').read_text())['rows'][0]['frames'];times=[f['clip_time_seconds']for f in frames]+[56/25];ti=floats([[t]for t in times],'SCALAR');out['accessors'][ti].update(min=[0],max=[times[-1]]);clip={'name':'Tree42 approved physical crown cycle','samplers':[],'channels':[]}
for phase,row in enumerate(rows):
 ai=floats([[int(i%14==phase)]*3 for i in range(15)],'VEC3');clip['samplers'].append({'input':ti,'output':ai,'interpolation':'STEP'});clip['channels'].append({'sampler':phase,'target':{'node':row['node'],'path':'scale'}})
out['animations']=[clip];out['buffers']=[{'byteLength':len(data)}];data.extend(b'\0'*(-len(data)%4));j=json.dumps(out,separators=(',',':')).encode();j+=b' '*(-len(j)%4);raw=struct.pack('<III',0x46546c67,2,28+len(j)+len(data))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(data),0x004e4942)+data;(O/'model.glb').write_bytes(raw);report={'status':'PACKED_COMPLETE_PHASE_APPEARANCES_PENDING_VERIFICATION','model_sha256':sha(raw),'model_bytes':len(raw),'pins':pins,'rows':rows};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report['model_bytes'],report['model_sha256'])

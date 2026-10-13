from pathlib import Path
import copy,hashlib,json,struct
B=Path(__file__).resolve().parent.parent;O=Path(__file__).resolve().parent/'packed-v3'
def h(b):return hashlib.sha256(b).hexdigest()
def load(p):
 b=p.read_bytes();n=struct.unpack_from('<I',b,12)[0];return json.loads(b[20:20+n]),b[28+n:]
def primitive(g,b,pr):
 def view(i):
  v=g['bufferViews'][i];return {'metadata':{k:x for k,x in v.items()if k not in ['buffer','byteOffset']},'payload':h(b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])}
 def accessor(i):
  a=copy.deepcopy(g['accessors'][i]);a['bufferView']=view(a['bufferView']);return a
 def texture(i):
  t=copy.deepcopy(g['textures'][i]);im=copy.deepcopy(g['images'][t['source']]);im['bufferView']=view(im['bufferView']);t['source']=im;t['sampler']=g['samplers'][t['sampler']];return t
 def refs(obj):
  if isinstance(obj,dict):
   for k,v in obj.items():
    if k.endswith('Texture') and isinstance(v,dict)and 'index'in v:v['index']=texture(v['index'])
    else:refs(v)
  elif isinstance(obj,list):
   for v in obj:refs(v)
 pr=copy.deepcopy(pr);pr['attributes']={k:accessor(v)for k,v in pr['attributes'].items()}
 if 'indices'in pr:pr['indices']=accessor(pr['indices'])
 if 'targets'in pr:pr['targets']=[{k:accessor(v)for k,v in t.items()}for t in pr['targets']]
 if 'material'in pr:pr['material']=copy.deepcopy(g['materials'][pr['material']]);refs(pr['material'])
 return h(json.dumps(pr,sort_keys=True).encode())
g,b=load(O/'model.glb');rows=[]
for phase in range(14):
 s,sb=load(B/f'coherent-owner-body-v27/phase-{phase:02}.glb');mo=phase*len(s['meshes']);no=phase*(len(s['nodes'])+1)
 for i,m in enumerate(s['meshes']):
  for j,p in enumerate(m['primitives']):
   a=primitive(s,sb,p);v=primitive(g,b,g['meshes'][mo+i]['primitives'][j]);assert a==v,(phase,i,j);rows.append({'phase':phase,'mesh':i,'primitive':j,'full_payload_signature':a})
 for i,node in enumerate(s['nodes']):
  a=copy.deepcopy(node);z=copy.deepcopy(g['nodes'][no+i]);z.pop('name',None);a.pop('name',None)
  if 'mesh'in z:z['mesh']-=mo
  if 'children'in z:z['children']=[v-no for v in z['children']]
  if 'weights'in a:a['weights']=[int(v==phase-1)for v in range(len(a['weights']))]
  assert a==z,(phase,i)
r={'status':'PASS_ALL14_FULL_PRIMITIVE_TEXTURE_PAYLOADS_AND_TRANSFORMS','model_sha256':h((O/'model.glb').read_bytes()),'primitive_count':len(rows),'rows':rows};(O/'payload-verification.json').write_text(json.dumps(r,indent=2)+'\n');print(r['status'],len(rows))

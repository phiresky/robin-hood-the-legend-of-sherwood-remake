from pathlib import Path
import json,struct,copy,hashlib
I=Path(__file__).resolve().parent;O=I/'editable-export-v5';O.mkdir(exist_ok=False)
def load(p):
 b=p.read_bytes();n=struct.unpack_from('<I',b,12)[0];return json.loads(b[20:20+n]),bytearray(b[28+n:])
s,sb=load(I/'packed-v3/model.glb');g,b=load(I/'editable-export-v3/model.glb');nodes={n['name']:i for i,n in enumerate(g['nodes']) if 'name' in n}; material_pairs=set()
for sn in s['nodes']:
 if 'mesh' not in sn:continue
 gn=g['nodes'][nodes[sn['name']]];sp=s['meshes'][sn['mesh']]['primitives'];gp=g['meshes'][gn['mesh']]['primitives'];assert len(sp)==len(gp)
 for a,z in zip(sp,gp):material_pairs.add((a['material'],z['material']))
for sm,gm in material_pairs:
 a=s['materials'][sm];z=g['materials'][gm]
 for scope in ['', 'pbrMetallicRoughness']:
  av=a if not scope else a.get(scope,{});zv=z if not scope else z.get(scope,{})
  for k,v in av.items():
   if not k.endswith('Texture'):continue
   st=s['textures'][v['index']];zt=g['textures'][zv[k]['index']];sam=copy.deepcopy(s['samplers'][st['sampler']]);g['samplers'].append(sam);zt['sampler']=len(g['samplers'])-1
for sn in s['nodes']:
 gn=g['nodes'][nodes[sn['name']]]
 for k in ['matrix','translation','rotation','scale']:
  gn.pop(k,None)
  if k in sn:gn[k]=copy.deepcopy(sn[k])
animations=[]
for anim in s['animations']:
 a=copy.deepcopy(anim)
 for c in a['channels']:c['target']['node']=nodes[s['nodes'][c['target']['node']]['name']]
 for sampler in a['samplers']:
  for k in ['input','output']:
   acc=copy.deepcopy(s['accessors'][sampler[k]]);v=copy.deepcopy(s['bufferViews'][acc['bufferView']]);raw=sb[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']];b.extend(b'\0'*(-len(b)%4));v['byteOffset']=len(b);v['buffer']=0;b.extend(raw);g['bufferViews'].append(v);acc['bufferView']=len(g['bufferViews'])-1;g['accessors'].append(acc);sampler[k]=len(g['accessors'])-1
 animations.append(a)
g['animations']=animations;g['buffers']=[{'byteLength':len(b)}];j=json.dumps(g,separators=(',',':')).encode();j+=b' '*(-len(j)%4);b+=b'\0'*(-len(b)%4);raw=struct.pack('<III',0x46546c67,2,28+len(j)+len(b))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(b),0x004e4942)+b;(O/'model.glb').write_bytes(raw);(O/'report.json').write_text(json.dumps({'status':'REPAIRED_EXPORT_PENDING_VERIFICATION','model_sha256':hashlib.sha256(raw).hexdigest(),'repairs':['Restore exact source STEP timing and phase roots','Restore per-primitive source texture samplers','Restore unchanged source node transforms lost beneath zero-scale phase roots'],'material_pairs':sorted(material_pairs)},indent=2)+'\n')

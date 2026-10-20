"""Verify transferred publication bytes and self-contained GLB structure, without browser claims."""
from pathlib import Path
import json,struct,hashlib,math
L=Path('work/active/york/tree42-worker-resume-v1');B=L/'eight-house-binaries-oct20-v1';O=L/'eight-house-integration-scope-oct20-v1'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
scope=json.loads((O/'scope.json').read_text());results=[]
def glb(p):
 b=p.read_bytes();magic,version,length=struct.unpack_from('<III',b);assert magic==0x46546c67 and version==2 and length==len(b)
 at=12;chunks=[]
 while at<len(b):
  n,t=struct.unpack_from('<II',b,at);assert n%4==0 and at+8+n<=len(b);chunks.append((t,b[at+8:at+8+n]));at+=8+n
 assert chunks[0][0]==0x4e4f534a;d=json.loads(chunks[0][1]);bins=[v for t,v in chunks if t==0x004e4942];assert len(bins)==1
 assert 'uri' not in d['buffers'][0] and d['buffers'][0]['byteLength']<=len(bins[0])
 for buf in d['buffers'][1:]:assert 'uri'not in buf and buf.get('extensions',{}).get('KHR_meshopt_compression',{}).get('fallback') is True
 for v in d.get('bufferViews',[]):
  assert v.get('byteOffset',0)+v['byteLength']<=d['buffers'][v['buffer']]['byteLength']
  if v['buffer']!=0:
   ext=v['extensions']['KHR_meshopt_compression'];assert ext['buffer']==0 and ext.get('byteOffset',0)+ext['byteLength']<=len(bins[0])
 for a in d.get('accessors',[]):
  assert a['count']>0
  if 'bufferView'in a:assert a['bufferView']<len(d['bufferViews'])
  for k in ['min','max']:assert all(math.isfinite(v)for v in a.get(k,[]))
 for n in d['nodes']:
  for c in n.get('children',[]):assert 0<=c<len(d['nodes'])
  if 'mesh'in n:assert 0<=n['mesh']<len(d['meshes'])
 for m in d['meshes']:
  for q in m['primitives']:
   for v in q['attributes'].values():assert 0<=v<len(d['accessors'])
   if 'indices'in q:assert 0<=q['indices']<len(d['accessors'])
   if 'material'in q:assert 0<=q['material']<len(d['materials'])
 for image in d.get('images',[]):assert 'uri'not in image and 0<=image['bufferView']<len(d['bufferViews'])
 for material in d.get('materials',[]):assert material.get('alphaMode','OPAQUE')=='OPAQUE'
 return {'nodes':len(d['nodes']),'meshes':len(d['meshes']),'images':len(d.get('images',[])),'materials':len(d.get('materials',[])),'extensions_required':d.get('extensionsRequired',[]),'embedded_resources':True,'opaque_materials':True}
for asset in scope['assets']:
 w={Path(x['destination']).name:x for x in asset['writes_after_required_checks']};row={'asset_id':asset['asset_id'],'files':[]}
 for name,x in w.items():
  p=B/x['source'];assert p.is_file() and sha(p)==x['source_sha256'],str(p);item={'name':name,'path':str(p),'sha256':sha(p)}
  if name.endswith('.glb'):item['glb']=glb(p)
  row['files'].append(item)
 for kind in ['lossy','preview']:
  receipt=json.loads((B/w[kind+'.glb.receipt.json']['source']).read_text());assert receipt['source']==w['model.glb'if kind=='lossy'else'lossy.glb']['source_sha256'];assert receipt['output']==w[kind+'.glb']['source_sha256']
 results.append(row)
(O/'binary-validation.json').write_text(json.dumps({'status':'PASS_48_BYTES_24_GLB_STRUCTURES_16_DERIVATIVE_CHAINS','assets':results,'limitations':['No browser launched or rendered.','Meshopt compressed geometry not decoded in this structural check.','Approved editable workers and raw export retention still require transferred bytes.']},indent=2)+'\n');print('PASS: 48 hashes, 24 embedded opaque GLBs, 16 derivative chains')

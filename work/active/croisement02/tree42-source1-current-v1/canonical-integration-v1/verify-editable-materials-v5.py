from pathlib import Path
import json,struct,hashlib,io,copy
from PIL import Image
I=Path(__file__).resolve().parent; O=I/'editable-export-v5'
def h(b): return hashlib.sha256(b).hexdigest()
def signatures(path):
 b=path.read_bytes(); n=struct.unpack_from('<I',b,12)[0]; g=json.loads(b[20:20+n]); data=b[28+n:]
 def texture(t):
  v=g['textures'][t['index']]; im=g['images'][v['source']]; bv=g['bufferViews'][im['bufferView']]; raw=data[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']]; image=Image.open(io.BytesIO(raw)).convert('RGBA'); s=g.get('samplers',[])[v['sampler']] if 'sampler' in v else {}
  return {'size':list(image.size),'rgba_sha256':h(image.tobytes()),'texCoord':t.get('texCoord',0),'extensions':t.get('extensions',{}),'sampler':{k:s.get(k,d) for k,d in [('wrapS',10497),('wrapT',10497),('magFilter',9729),('minFilter',9987)]}}
 rows=[]; by_index={}
 used={p['material'] for mesh in g['meshes'] for p in mesh['primitives'] if 'material' in p}
 for index,m in enumerate(g['materials']):
  if index not in used:continue
  p=m.get('pbrMetallicRoughness',{}); row={'alphaMode':m.get('alphaMode','OPAQUE'),'doubleSided':m.get('doubleSided',False),'baseColorFactor':p.get('baseColorFactor',[1,1,1,1]),'metallicFactor':p.get('metallicFactor',1),'roughnessFactor':p.get('roughnessFactor',1),'emissiveFactor':m.get('emissiveFactor',[0,0,0]),'extensions':m.get('extensions',{})}
  if row['alphaMode']=='MASK':row['alphaCutoff']=m.get('alphaCutoff',0.5)
  for k,v in list(m.items())+list(p.items()):
   if k.endswith('Texture'): row[k]=texture(v)
  rows.append(row);by_index[index]=row
 return {'sha256':h(b),'materials':rows,'node_materials':{n['name']:[by_index[p['material']] for p in g['meshes'][n['mesh']]['primitives']] for n in g['nodes'] if 'mesh' in n},'animations':[{'name':a.get('name'),'channels':len(a['channels'])} for a in g.get('animations',[])]}
a=signatures(I/'packed-v3/model.glb');b=signatures(O/'model.glb'); missing=[r for r in a['materials'] if r not in b['materials']]; extra=[r for r in b['materials'] if r not in a['materials']]; assignment_equal=a['node_materials']==b['node_materials']; result={'status':'PASS' if not missing and not extra and assignment_equal else 'FAIL_MATERIAL_SEMANTICS','all_phase_primitive_assignment_equal':assignment_equal,'source':a,'export':b,'missing':missing,'extra':extra};(O/'material-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(result['status'],len(missing),len(extra),b['animations'])

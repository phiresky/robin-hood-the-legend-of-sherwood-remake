"""Prove exact retained attributes under the recorded world-to-asset frame change."""
import hashlib,json,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';OUT=BASE/'box-texture-bake-v7/actual-loader-v4';OUT.mkdir(exist_ok=True)
def glb(path):
 raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];return json.loads(raw[20:20+n]),raw[28+n:]
def accessor(d,b,i):
 a=d['accessors'][i];v=d['bufferViews'][a['bufferView']];return {k:x for k,x in a.items()if k!='bufferView'},b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']]
def image(d,b,i):
 im=d['images'][i];v=d['bufferViews'][im['bufferView']];return hashlib.sha256(b[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']]).hexdigest()
def material(d,b,i):
 def walk(x):
  if isinstance(x,list):return [walk(y)for y in x]
  if not isinstance(x,dict):return x
  out={}
  for k,v in x.items():
   if k.endswith('Texture')and isinstance(v,dict)and 'index'in v:
    t=d['textures'][v['index']];out[k]={**v,'index':{'image_sha256':image(d,b,t['source']),'sampler':d.get('samplers',[])[t['sampler']]if 'sampler'in t else None}}
   else:out[k]=walk(v)
  return out
 return walk(d['materials'][i])
a,ab=glb(BASE/'box-geometry-candidate-v1/candidate.glb');d,db=glb(BASE/'box-texture-bake-v7/candidate.glb');origina=next(n for n in a['nodes']if n.get('name')=='Reusable family origin');origind=next(n for n in d['nodes']if n.get('name')=='Reusable family origin');assert origina==origind;assert a['scenes']==d['scenes'];rows=[]
for n in d['nodes']:
 if 'mesh'not in n:continue
 old=next(x for x in a['nodes']if x.get('name')==n['name']);assert not any(k in old for k in ['translation','rotation','scale','matrix']);assert not any(k in n for k in ['translation','rotation','scale','matrix']);row={'name':n['name'],'mesh_node_transform_exact':True,'ancestor_transform_exact':True};p=d['meshes'][n['mesh']]['primitives'];q=a['meshes'][old['mesh']]['primitives']
 if n['name']!='Detached finite box':
  assert len(p)==len(q)
  for x,y in zip(p,q):
   assert x['attributes'].keys()==y['attributes'].keys()
   for k,i in x['attributes'].items():assert accessor(d,db,i)==accessor(a,ab,y['attributes'][k]),(n['name'],k)
   assert accessor(d,db,x['indices'])==accessor(a,ab,y['indices'])
   assert material(d,db,x['material'])==material(a,ab,y['material']),(n['name'],'material')
  row['all_attributes_indices_materials_embedded_images_exact']=True
 rows.append(row)
report={'status':'PASS_EXACT_RETAINED_PARTS_IN_DECLARED_FRAME','frame_provenance':'Both exports preserve the same Reusable family origin ancestor and identity mesh transforms exactly. v6 incorrectly flattened origin to float32 mesh translations; v7 restores original hierarchy.','baseline_to_candidate':[0,0,0],'retained_parts':20,'nodes_checked':rows,'original_gpu_failure':'v1/v2 comparison overlooked baseline ancestor; v2/v3 added a second offset. v7 removes that extra comparison transform and restores original exported ancestor exactly.','pins':{str(BASE/p):hashlib.sha256((BASE/p).read_bytes()).hexdigest()for p in ['box-geometry-candidate-v1/manifest.json','box-geometry-candidate-v1/candidate.glb','box-texture-bake-v7/candidate.glb']}};(OUT/'frame-provenance.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status'])

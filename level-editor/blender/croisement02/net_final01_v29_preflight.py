"""Audit the private v29 final01 phase fixture; does not establish full delivery readiness."""
import json,struct,hashlib,io,sys
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(sys.argv[1]).resolve()
P=ROOT/'input/final01-phase-materials-v29'
sha=lambda b:hashlib.sha256(b).hexdigest()
receipt=json.loads((P/'receipt.json').read_text());frames=json.loads((P/'material-frames.json').read_text())
source=next(r for r in json.loads((ROOT/'input/source-frames.json').read_text()) if r['family']=='piege01e')
source_frames=[r for r in source['frames'] if r['state']=='final']
b=(P/'piege01e-final.glb').read_bytes();assert sha(b)==receipt['model_sha256'];assert b[:4]==b'glTF'
n=struct.unpack_from('<I',b,12)[0];g=json.loads(b[20:20+n]);binary=b[28+n:]
assert len(frames)==len(source_frames)==14
assert sum(f['duration_ticks'] for f in frames)==42
assert len(g['animations'])==1
clip=g['animations'][0];assert clip['name']=='Private native terminal cloth envelope'
for sampler in clip['samplers']:
 a=g['accessors'][sampler['input']];v=g['bufferViews'][a['bufferView']]
 assert a['componentType']==5126 and a['type']=='SCALAR' and not a.get('sparse') and v['buffer']==0
 times=[struct.unpack_from('<f',binary,v.get('byteOffset',0)+a.get('byteOffset',0)+i*v.get('byteStride',4))[0]*25 for i in range(a['count'])]
 assert times[0]==0 and all(x<y for x,y in zip(times,times[1:])) and times[-1]>=42-1e-5

def payload(texture_index):
 image=g['images'][g['textures'][texture_index]['source']];assert 'uri' not in image
 view=g['bufferViews'][image['bufferView']];assert view['buffer']==0
 return binary[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']]

rows=[];keys=None;errors=[]
for i,(f,s) in enumerate(zip(frames,source_frames)):
 assert s['frame']==i and f['duration_ticks']==s['delay']+1
 targets={(x['node'],x['slot']) for x in f['materials']};assert len(targets)==len(f['materials'])==7
 if keys is None:keys=targets
 assert targets==keys
 for binding in f['materials']:
  matches=[node for node in g['nodes'] if node.get('name')==binding['node'] and 'mesh' in node];assert len(matches)==1
  primitives=g['meshes'][matches[0]['mesh']]['primitives'];assert len(primitives)==1 and binding['slot']==0
  primitive=primitives[0];assert 'TEXCOORD_'+str(binding['tex_coord']) in primitive['attributes']
  m=g['materials'][binding['material_index']];original=g['materials'][primitive['material']]
  assert m['name']==binding['material_name'] and m.get('alphaMode','OPAQUE')==binding['alpha_mode']==original.get('alphaMode','OPAQUE')
  info=m['pbrMetallicRoughness']['baseColorTexture'];assert info['index']==binding['texture_index'];assert info.get('extensions',{}).get('KHR_texture_transform',{}).get('texCoord',info.get('texCoord',0))==binding['tex_coord']
  for k in ['source_ownership_fill','source_ownership_alpha','opacity_semantics','source_ownership_semantics','source_ownership_channel','foliage_physical_opacity','export_complementary_binary_ownership']:
   assert m.get('extras',{}).get(k)==original.get('extras',{}).get(k),(binding['node'],k)
  assert m.get('extensions',{}).get('KHR_materials_unlit')==original.get('extensions',{}).get('KHR_materials_unlit')
  raw=payload(binding['texture_index']);origraw=payload(original['pbrMetallicRoughness']['baseColorTexture']['index'])
  current=np.array(Image.open(io.BytesIO(raw)).convert('RGBA'));old=np.array(Image.open(io.BytesIO(origraw)).convert('RGBA'));assert current.shape==old.shape
  unknown=old[:,:,3]==0;changed=np.any(current!=old,axis=2)
  row={'frame':i,'node':binding['node'],'uv_channel':binding['tex_coord'],'image_sha256':sha(raw),'dimensions':[current.shape[1],current.shape[0]],'changed_texels':int(changed.sum()),'changed_inferred_texels':int((changed&unknown).sum()),'changed_alpha_texels':int((current[:,:,3]!=old[:,:,3]).sum()),'frame0_bytes_identical':raw==origraw if i==0 else None,'frame0_rgba_identical':bool(np.array_equal(current,old)) if i==0 else None}
  if row['changed_inferred_texels'] or row['changed_alpha_texels'] or (i==0 and row['changed_texels']):errors.append(row)
  rows.append(row)
report={'status':'PASS' if not errors else 'FAIL','scope':'Actual Net01 empty final phase only; no assembled StateDeliveryContract, native RGB orientation, browser sampling, transition, other variants, or GPU disposal proof','model_sha256':sha(b),'material_frames_sha256':sha((P/'material-frames.json').read_bytes()),'source_frames_sha256':sha((ROOT/'input/source-frames.json').read_bytes()),'frame_count':len(frames),'duration_ticks':42,'bindings':len(rows),'clip':clip['name'],'clip_channels':len(clip['channels']),'rows':rows,'errors':errors,'notes':['All seven frame0 images preserve decoded RGBA exactly but their encoded PNG bytes differ; pixel identity is established, encoded-byte identity is not.']}
(ROOT/'actual-v29-cpu-report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k not in ['rows','errors']}));print('errors',len(errors));print('changed_texels',sum(r['changed_texels'] for r in rows))
assert not errors,errors[:2]

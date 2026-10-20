from pathlib import Path
import json,struct,hashlib,io
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree
O=Path(__file__).resolve().parent

def read(path,origin=None):
 b=Path(path).read_bytes();n=struct.unpack_from('<I',b,12)[0];d=json.loads(b[20:20+n]);data=b[28+n:]
 def acc(i):
  a=d['accessors'][i];v=d['bufferViews'][a['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]);w={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']];return np.ndarray((a['count'],w),dtype=dt,buffer=data,offset=v.get('byteOffset',0)+a.get('byteOffset',0),strides=(v.get('byteStride',dt.itemsize*w),dt.itemsize)).copy()
 images=[]
 for im in d.get('images',[]):
  v=d['bufferViews'][im['bufferView']];raw=data[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']];rgba=np.array(Image.open(io.BytesIO(raw)).convert('RGBA'));images.append(hashlib.sha256(rgba.tobytes()+str(rgba.shape).encode()).hexdigest())
 mats=[]
 for material in d.get('materials',[]):
  m=json.loads(json.dumps(material));m.pop('name',None);m.pop('extras',None);bindings=[]
  def visit(o):
   if not isinstance(o,dict):return
   for k,v in o.items():
    if k.endswith('Texture')and isinstance(v,dict)and 'index'in v:
     t=d['textures'][v['index']];uv=v.get('extensions',{}).get('KHR_texture_transform',{}).get('texCoord',v.get('texCoord',0));bindings.append((k,uv));v['index']=images[t['source']];v.pop('texCoord',None);v['sampler']=d.get('samplers',[])[t['sampler']]if'sampler'in t else None
     if 'extensions'in v and'KHR_texture_transform'in v['extensions']:v['extensions']['KHR_texture_transform'].pop('texCoord',None)
    elif isinstance(v,dict):visit(v)
  visit(m);mats.append((json.dumps(m,sort_keys=True),bindings))
 result={}
 def visit(i,parent):
  node=d['nodes'][i];local=np.eye(4)
  if origin is not None and node.get('name')=='map':assert not any(k in node for k in ['translation','scale','matrix'])
  elif'matrix'in node:local=np.array(node['matrix']).reshape(4,4).T
  else:
   assert not any(k in node for k in ['rotation','scale']),node.get('name');local[:3,3]=node.get('translation',[0,0,0])
  world=parent@local
  if'mesh'in node:
   rows=[]
   for p in d['meshes'][node['mesh']]['primitives']:
    pos=acc(p['attributes']['POSITION']);pos=(np.c_[pos,np.ones(len(pos))]@world.T)[:,:3];pos+=np.array(origin or[0,0,0]);idx=acc(p['indices']).reshape(-1,3);mat,bindings=mats[p['material']];uvs=[(role,acc(p['attributes']['TEXCOORD_'+str(channel)]))for role,channel in bindings];rows.append({'positions':pos[idx],'uvs':[(role,uv[idx])for role,uv in uvs],'material':mat})
   assert node['name']not in result;result[node['name']]=rows
  for child in node.get('children',[]):visit(child,world)
 for i in d['scenes'][d.get('scene',0)]['nodes']:visit(i,np.eye(4))
 return result


import sys
bundle=Path(__file__).resolve().parents[1];aid=sys.argv[1];output=Path(sys.argv[2]).resolve();entry=next(x for x in json.loads((bundle/'portable-manifest.json').read_text())['assets']if x['asset_id']==aid);metadata=[{'kind':'static-house','asset':aid,'approved_glb':str(bundle/entry['approved_raw_export']['path'])}];report=[]
for spec in metadata:
 if spec['kind']!='static-house':continue
 aid=spec['asset'];before=read(spec['approved_glb']);wanted_positions=np.concatenate([p['positions'].reshape(-1,3)for ps in before.values()for p in ps]);lo=wanted_positions.min(axis=0);hi=wanted_positions.max(axis=0);pivot=[(lo[0]+hi[0])/2,(lo[1]+hi[1])/2,lo[2]];after=read(output/'model.glb',pivot);assert before.keys()==after.keys(),(aid,'nodes')
 for name,primitives in before.items():
  wanted=np.concatenate([p['positions'].reshape(-1,3)for p in primitives]);tree=cKDTree(wanted)
  def keys(items):
   result=[]
   for p in items:
    distance,index=tree.query(p['positions'].reshape(-1,3));assert distance.max()<.001,(aid,name,float(distance.max()));ids=index.reshape(-1,3);positions=wanted[ids];quant=np.round(positions,5)
    for k,tri in enumerate(quant):
     corners=[]
     for c,pos in enumerate(tri):corners.append((tuple(pos),tuple((role,tuple(np.round(uv[k,c],6)))for role,uv in p['uvs'])))
     oriented=min(tuple(corners[z:]+corners[:z])for z in range(3));result.append((p['material'],oriented))
   return sorted(result)
  assert keys(primitives)==keys(after[name]),(aid,name,'triangle/material/UV disagreement')
 report.append({'asset':aid,'status':'PASS','pivot_from_approved_source_bounds':pivot,'scope':'Fresh standard export from retained packed worker vs approved raw oriented triangles, UV, materials and decoded RGBA; position tolerance0.001'})
(output/'surface-equivalence.json').write_text(json.dumps({'status':'PASS','assets':report},indent=2)+'\n')

"""Find actual opaque wood-edge / leaf-surface contacts in a saved Tree18 GLB."""
from pathlib import Path
import argparse, hashlib, io, json, re, struct
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);p.add_argument('--local-sprays',action='store_true');a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=raw[28+n:]
def arr(i):
 acc=d['accessors'][i];view=d['bufferViews'][acc['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[acc['componentType']]);w={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[acc['type']];return np.ndarray((acc['count'],w),dtype=dt,buffer=blob,offset=view.get('byteOffset',0)+acc.get('byteOffset',0),strides=(view.get('byteStride',dt.itemsize*w),dt.itemsize)).copy()
world={}
def walk(i,parent):
 node=d['nodes'][i];m=np.eye(4)
 if 'matrix'in node:m=np.array(node['matrix']).reshape(4,4).T
 else:
  x,y,z,w=node.get('rotation',[0,0,0,1]);m[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])@np.diag(node.get('scale',[1,1,1]));m[:3,3]=node.get('translation',[0,0,0])
 world[i]=parent@m
 for child in node.get('children',[]):walk(child,world[i])
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
ni=next(i for i,x in enumerate(d['nodes'])if x.get('name')=='coherent-inferred-interior-UNKNOWN');primitives=d['meshes'][d['nodes'][ni]['mesh']]['primitives'];prim=next(pr for pr in primitives if d['materials'][pr['material']].get('name')==('Tree18 local leaf clusters UNKNOWN'if a.local_sprays else'EXPLICIT_UNKNOWN_LEAF_INTERIOR'));assert a.local_sprays or d['accessors'][prim['attributes']['POSITION']]['count']==48,'Terminal-only audit requires retained48-vertex fixtures; use actual-crown audit after replacement';m=world[ni];verts=arr(prim['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];indices=arr(prim['indices']).reshape(-1,3);uv=arr(prim['attributes']['TEXCOORD_0']);mat=d['materials'][prim['material']];tx=d['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']];image=d['images'][tx['source']];bv=d['bufferViews'][image['bufferView']];im=np.array(Image.open(io.BytesIO(blob[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']])).convert('RGBA'));height,width=im.shape[:2];rows=[]
for support in range(8):
 leafidx=indices[len(indices)-64+support*8:len(indices)-64+(support+1)*8]
 if a.local_sprays:
  woodidx=next(i for i,x in enumerate(d['nodes'])if x.get('name')==f'Physical inferred Tree18 inferred crown support{support:02}');wm=world[woodidx];woodpoints=[]
  for wp in d['meshes'][d['nodes'][woodidx]['mesh']]['primitives']:
   if d['materials'][wp['material']].get('alphaMode','OPAQUE')=='OPAQUE':woodpoints.append(arr(wp['attributes']['POSITION'])@wm[:3,:3].T+wm[:3,3])
  woodpoints=np.concatenate(woodpoints);triangles=verts[indices];near=((triangles.max(1)>=woodpoints.min(0)-1e-6)&(triangles.min(1)<=woodpoints.max(0)+1e-6)).all(1);leafidx=indices[near]
 leaftri=verts[leafidx];contacts=[]
 if not len(leaftri):
  rows.append({'support':support,'opaque_intersections':0,'examples':[]});continue
 nodeidx=next(i for i,x in enumerate(d['nodes'])if x.get('name')==f'Physical inferred Tree18 inferred crown support{support:02}')
 node=d['nodes'][nodeidx];m=world[nodeidx]
 for primitive in d['meshes'][node['mesh']]['primitives']:
  material=d['materials'][primitive['material']]
  if material.get('alphaMode','OPAQUE')!='OPAQUE':continue
  v=arr(primitive['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];tri=v[arr(primitive['indices']).reshape(-1,3)]
  near=((tri.max(1)>=leaftri.min((0,1))-1e-6)&(tri.min(1)<=leaftri.max((0,1))+1e-6)).all(1);tri=tri[near]
  starts=tri[:,[0,1,2]].reshape(-1,3);ends=tri[:,[1,2,0]].reshape(-1,3);direction=ends-starts
  for face,t in enumerate(leaftri):
   e1=t[1]-t[0];e2=t[2]-t[0];h=np.cross(direction,e2);det=h@e1;valid=abs(det)>1e-10;inv=np.zeros(len(det));inv[valid]=1/det[valid];q=starts-t[0];u=np.einsum('ij,ij->i',q,h)*inv;cross=np.cross(q,e1);v=np.einsum('ij,ij->i',direction,cross)*inv;distance=(cross@e2)*inv;valid&=(u>=0)&(v>=0)&(u+v<=1)&(distance>=0)&(distance<=1)
   for j in np.flatnonzero(valid):
    weights=np.array([1-u[j]-v[j],u[j],v[j]]);texuv=weights@uv[leafidx[face]];x=int(np.clip(np.floor(texuv[0]*width),0,width-1));y=int(np.clip(np.floor(texuv[1]*height),0,height-1));alpha=int(im[y,x,3])
    if alpha>=128:contacts.append({'leaf_face':face,'point':(starts[j]+distance[j]*direction[j]).tolist(),'leaf_source_pixel':[x,y],'leaf_alpha':alpha,'wood_material':material['name']})
 rows.append({'support':support,'opaque_intersections':len(contacts),'examples':contacts[:4]})
result={'status':'PASS_EIGHT_OPAQUE_SUPPORT_CONTACTS'if all(x['opaque_intersections']for x in rows)else'HOLD_MISSING_OPAQUE_SUPPORT_CONTACT','model_sha256':hashlib.sha256(raw).hexdigest(),'rows':rows,'leaf_scope':'actual local spray faces'if a.local_sprays else'retained terminal contact faces','limits':['Actual wood-edge/leaf-face crossing sampled at nearest alpha, not filtered GPU footprint.','Only opaque wood primitives qualify; masked wood deliberately excluded.','This proves local contact, not all foliage connectivity or external collision clearance.']};a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))

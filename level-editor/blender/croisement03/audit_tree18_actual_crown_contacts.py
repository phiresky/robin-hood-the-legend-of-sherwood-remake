"""Find actual opaque wood-edge / leaf-surface contacts in a saved Tree18 GLB."""
from pathlib import Path
import argparse, hashlib, io, json, re, struct
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=raw[28+n:]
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
leaf_primitives=[]
for ni,nd in enumerate(d['nodes']):
 name=nd.get('name','')
 if ni not in world:continue
 observed=name.startswith('Static physical Tree18 static gold lobe') or re.fullmatch(r'tree18-source-phase-00-lobe-\d\d',name)
 inferred=name=='coherent-inferred-interior-UNKNOWN'
 if not(observed or inferred)or'mesh'not in nd:continue
 for prim in d['meshes'][nd['mesh']]['primitives']:
  mat=d['materials'][prim['material']];mn=mat.get('name','')
  if not('observed front'in mn or mn=='Tree18 local leaf clusters UNKNOWN'):continue
  m=world[ni];verts=arr(prim['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];idx=arr(prim['indices']).reshape(-1,3);uv=arr(prim['attributes']['TEXCOORD_0']);tx=d['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']];bv=d['bufferViews'][d['images'][tx['source']]['bufferView']];off=bv.get('byteOffset',0);im=np.array(Image.open(io.BytesIO(blob[off:off+bv['byteLength']])).convert('RGBA'));leaf_primitives.append((name,verts,idx,uv,im))
rows=[]
for ni,nd in enumerate(d['nodes']):
 name=nd.get('name','')
 if not(name.startswith('Physical inferred Tree18 inferred crown support') or name=='scenery-tree18-united-forks-approved-triangles'):continue
 m=world[ni];wood=[]
 for pr in d['meshes'][nd['mesh']]['primitives']:
  if d['materials'][pr['material']].get('alphaMode','OPAQUE')!='OPAQUE':continue
  v=arr(pr['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];wood.append(v[arr(pr['indices']).reshape(-1,3)])
 assert wood,name
 wood=np.concatenate(wood);lo=wood.min((0,1));hi=wood.max((0,1));contacts=[]
 for leafname,verts,indices,uv,im in leaf_primitives:
  triangles=verts[indices];near=((triangles.max(1)>=lo-1e-6)&(triangles.min(1)<=hi+1e-6)).all(1);leafidx=indices[near];leaftri=triangles[near];height,width=im.shape[:2]
  if not len(leaftri):continue
  woodnear=((wood.max(1)>=leaftri.min((0,1))-1e-6)&(wood.min(1)<=leaftri.max((0,1))+1e-6)).all(1);tri=wood[woodnear];starts=tri[:,[0,1,2]].reshape(-1,3);ends=tri[:,[1,2,0]].reshape(-1,3);direction=ends-starts
  for face,t in enumerate(leaftri):
   e1=t[1]-t[0];e2=t[2]-t[0];h=np.cross(direction,e2);det=h@e1;valid=abs(det)>1e-10;inv=np.zeros(len(det));inv[valid]=1/det[valid];q=starts-t[0];u=np.einsum('ij,ij->i',q,h)*inv;cross=np.cross(q,e1);vv=np.einsum('ij,ij->i',direction,cross)*inv;distance=(cross@e2)*inv;valid&=(u>=0)&(vv>=0)&(u+vv<=1)&(distance>=-0.002/np.maximum(np.linalg.norm(direction,axis=1),1e-9))&(distance<=1+0.002/np.maximum(np.linalg.norm(direction,axis=1),1e-9))
   for j in np.flatnonzero(valid):
    weights=np.array([1-u[j]-vv[j],u[j],vv[j]]);texuv=weights@uv[leafidx[face]];x=int(np.clip(np.floor(texuv[0]*width),0,width-1));y=int(np.clip(np.floor(texuv[1]*height),0,height-1))
    if im[y,x,3]>=128:contacts.append({'leaf_node':leafname,'point':(starts[j]+distance[j]*direction[j]).tolist()})
 rows.append({'wood_node':name,'actual_leaf_surface_intersections':len(contacts),'examples':contacts[:4]})
result={'status':'ALL_SUPPORTS_INTERSECT_ACTUAL_CROWN'if all(r['actual_leaf_surface_intersections']for r in rows)else'HOLD_SUPPORTS_WITHOUT_ACTUAL_CROWN_CONTACT','model_sha256':hashlib.sha256(raw).hexdigest(),'rows':rows,'contact_tolerance_world':0.002,'scope':'All static andphase00 observed source fronts plus inferred sprays; excludes retained terminal leaf fixtures.','limits':['Opaque wood-edge/alpha-leaf intersection with0.002world endpoint tolerance for saved-float contact;  not per-leaf branch connectivity or containment.']};a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))

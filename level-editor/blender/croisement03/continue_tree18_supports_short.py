"""Continue retained support branches into nearby actual opaque inferred crown leaves; discard terminal fixtures."""
import argparse,hashlib,io,json,math,re,struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion
from scipy.spatial import cKDTree
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);p.add_argument('--supports',type=int,nargs='+',default=list(range(2,8)));a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=bytearray(raw[28+n:]);world={};s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=np.array([0,s,c]);screenx=np.array([1,0,0]);down=np.array([0,-c,s])
def arr(i):
 ac=d['accessors'][i];bv=d['bufferViews'][ac['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[ac['componentType']]);cols={'SCALAR':1,'VEC2':2,'VEC3':3}[ac['type']];return np.ndarray((ac['count'],cols),dtype=dt,buffer=blob,offset=bv.get('byteOffset',0)+ac.get('byteOffset',0),strides=(bv.get('byteStride',dt.itemsize*cols),dt.itemsize)).copy()
def walk(i,parent):
 nd=d['nodes'][i];m=np.eye(4)
 if 'matrix'in nd:m=np.array(nd['matrix']).reshape(4,4).T
 else:
  x,y,z,w=nd.get('rotation',[0,0,0,1]);m[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])@np.diag(nd.get('scale',[1,1,1]));m[:3,3]=nd.get('translation',[0,0,0])
 world[i]=parent@m
 for j in nd.get('children',[]):walk(j,world[i])
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
def project(v):return np.stack([v[:,0]+437,(v[:,2]+869)*s-v[:,1]*c],1)
def add(v,kind,ctype):
 v=np.ascontiguousarray(v);blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(v.tobytes());bi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':v.nbytes});ai=len(d['accessors']);ac={'bufferView':bi,'componentType':ctype,'count':len(v),'type':kind}
 if kind=='VEC3':ac.update(min=v.min(0).tolist(),max=v.max(0).tolist())
 d['accessors'].append(ac);return ai
# Select static source surfaces only: their presence does not depend on a wind phase.
leaf_centers=np.full((960,1408,3),np.nan);leaf_normals=np.zeros((960,1408,3));leaf_depth=np.full((960,1408),-np.inf);leaf_owner={}
for ni,nd in enumerate(d['nodes']):
 if not nd.get('name','').startswith('Static physical Tree18 static gold lobe'):continue
 m=world[ni]
 for pr in d['meshes'][nd['mesh']]['primitives']:
  if 'observed front'not in d['materials'][pr['material']].get('name',''):continue
  v=arr(pr['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];quads=v.reshape(-1,4,3);centers=quads.mean(1);xy=np.floor(project(centers)).astype(int);normals=np.cross(quads[:,1]-quads[:,0],quads[:,3]-quads[:,0]);normals/=np.linalg.norm(normals,axis=1)[:,None];dep=centers@ray
  for j,(x,y)in enumerate(xy):
   if dep[j]>leaf_depth[y,x]:leaf_depth[y,x]=dep[j];leaf_centers[y,x]=centers[j];leaf_normals[y,x]=normals[j];leaf_owner[(x,y)]=nd['name']
covered=np.isfinite(leaf_depth);safe=binary_erosion(covered,iterations=1)
# These old six-vertex terminal leaf polyhedra only certified local contact;
# they are replaced by connections to real opaque crown surfaces.
interior=next(nd for nd in d['nodes']if nd.get('name')=='coherent-inferred-interior-UNKNOWN');mesh=d['meshes'][interior['mesh']];removed=sum(d['accessors'][pr['attributes']['POSITION']]['count']for pr in mesh['primitives']if d['materials'][pr['material']].get('name')=='EXPLICIT_UNKNOWN_LEAF_INTERIOR');mesh['primitives']=[pr for pr in mesh['primitives']if d['materials'][pr['material']].get('name')!='EXPLICIT_UNKNOWN_LEAF_INTERIOR']
mat=len(d['materials']);d['materials'].append({'name':'Tree18 new hidden twig UNKNOWN appearance','doubleSided':False,'pbrMetallicRoughness':{'baseColorFactor':[.1274,.1274,.1274,1],'metallicFactor':0,'roughnessFactor':1},'extensions':{'KHR_materials_unlit':{}}})
# Nearby opaque inferred leaf faces provide actual short branch destinations.
ni=next(i for i,nd in enumerate(d['nodes'])if nd.get('name')=='coherent-inferred-interior-UNKNOWN');lm=world[ni]
samples_leaf=[];normals_leaf=[]
for lp in mesh['primitives']:
 if d['materials'][lp['material']].get('name')!='Tree18 local leaf clusters UNKNOWN':continue
 lv=arr(lp['attributes']['POSITION'])@lm[:3,:3].T+lm[:3,3];li=arr(lp['indices']).reshape(-1,3);luv=arr(lp['attributes']['TEXCOORD_0']);lmat=d['materials'][lp['material']];tx=d['textures'][lmat['pbrMetallicRoughness']['baseColorTexture']['index']];bv=d['bufferViews'][d['images'][tx['source']]['bufferView']];off=bv.get('byteOffset',0);lim=np.array(Image.open(io.BytesIO(blob[off:off+bv['byteLength']])).convert('RGBA'));lh,lw=lim.shape[:2];ltri=lv[li];ln=np.cross(ltri[:,1]-ltri[:,0],ltri[:,2]-ltri[:,0]);ln/=np.linalg.norm(ln,axis=1)[:,None]
 for bary in [[1/3]*3,[.6,.2,.2],[.2,.6,.2],[.2,.2,.6],[.8,.1,.1],[.1,.8,.1],[.1,.1,.8]]:
  q=np.einsum('ntc,t->nc',ltri,bary);uvq=np.einsum('ntc,t->nc',luv[li],bary);ix=np.clip((uvq[:,0]*lw).astype(int),0,lw-1);iy=np.clip((uvq[:,1]*lh).astype(int),0,lh-1);ok=lim[iy,ix,3]>=128;samples_leaf.append(q[ok]);normals_leaf.append(ln[ok])
leaf_samples=np.concatenate(samples_leaf);leaf_sample_normals=np.concatenate(normals_leaf);nearest=cKDTree(leaf_samples)
records=[]
for support in a.supports:
 ni=next(i for i,nd in enumerate(d['nodes'])if nd.get('name')==f'Physical inferred Tree18 inferred crown support{support:02}');nd=d['nodes'][ni];m=world[ni];triangles=[]
 for pr in d['meshes'][nd['mesh']]['primitives']:
  if d['materials'][pr['material']].get('alphaMode','OPAQUE')!='OPAQUE':continue
  v=arr(pr['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];triangles.append(v[arr(pr['indices']).reshape(-1,3)])
 triangles=np.concatenate(triangles);samples=np.concatenate([triangles.mean(1),triangles[:,0],triangles[:,1],triangles[:,2]])
 xy=np.floor(project(samples)).astype(int);valid=(xy[:,0]>=0)&(xy[:,0]<1408)&(xy[:,1]>=0)&(xy[:,1]<960);ids0=np.flatnonzero(valid);ids=ids0[safe[xy[ids0,1],xy[ids0,0]]];thin=False
 if not len(ids):
  ids=ids0[covered[xy[ids0,1],xy[ids0,0]]];thin=True
 assert len(ids),f'no static source-covered wood sample {support}'
 distances,targets=nearest.query(samples[ids],k=32);order=np.argsort(distances.ravel());chosen=None
 for flat in order:
  wi,ti=divmod(int(flat),32);length=float(distances[wi,ti])
  if length>35:break
  if length<.2:continue
  choice=ids[wi];target=int(targets[wi,ti]);start=samples[choice];end=leaf_samples[target];normal=leaf_sample_normals[target];direction=(end-start)/length
  if abs(normal@direction)<.2:continue
  line=start[None]+np.linspace(0,1,20)[:,None]*(end-start);xyline=np.floor(project(line)).astype(int)
  if np.any(xyline<0)or np.any(xyline[:,0]>=1408)or np.any(xyline[:,1]>=960):continue
  allowed=covered if thin else safe
  if not allowed[xyline[:,1],xyline[:,0]].all():continue
  if np.any(line@ray>=leaf_depth[xyline[:,1],xyline[:,0]]-.01):continue
  chosen=(choice,start.copy(),end.copy(),normal.copy(),direction.copy(),length);break
 assert chosen is not None,f'no short source-safe inferred-leaf continuation {support}'
 choice,start,end,normal,direction,length=chosen;x,y=xy[choice];target_leaf=end.copy();start=start-direction*.35;end=end+direction*.05
 axis=np.array([0,1,0])if abs(direction[1])<.9 else np.array([1,0,0]);u=np.cross(direction,axis);u/=np.linalg.norm(u);v=np.cross(direction,u)
 vertices=[];rings=4;segments=8
 for ring in range(rings):
  t=ring/(rings-1);center=start*(1-t)+end*t;radius=(.12 if thin else .35)*(1-t)+(.07 if thin else .12)*t
  for j in range(segments):
   angle=2*math.pi*j/segments;vertices.append(center+radius*(math.cos(angle)*u+math.sin(angle)*v))
 vertices.extend([start,end]);faces=[]
 for k in range(rings-1):
  for j in range(segments):
   aa=k*segments+j;bb=k*segments+(j+1)%segments;cc=bb+segments;dd=aa+segments;faces += [[aa,bb,cc],[aa,cc,dd]]
 for j in range(segments):faces += [[rings*segments,(j+1)%segments,j],[rings*segments+1,(rings-1)*segments+j,(rings-1)*segments+(j+1)%segments]]
 vertices=np.array(vertices);faces=np.array(faces,dtype='<u4');volume=float(np.einsum('ij,ij->i',vertices[faces[:,0]],np.cross(vertices[faces[:,1]],vertices[faces[:,2]])).sum()/6)
 if volume<0:faces=faces[:,[0,2,1]];volume=-volume
 assert volume>0
 inv=np.linalg.inv(m);local=(vertices@inv[:3,:3].T+inv[:3,3]).astype('<f4');faces=faces.reshape(-1)
 d['meshes'][nd['mesh']]['primitives'].append({'attributes':{'POSITION':add(local,'VEC3',5126)},'indices':add(faces,'SCALAR',5125),'material':mat})
 records.append({'support':support,'length':length,'closed_signed_volume':volume,'static_source_pixel':[int(x),int(y)],'source_leaf':'actual opaque inferred leaf spray','target_leaf_world':target_leaf.tolist(),'start_world':start.tolist(),'end_world':end.tolist(),'leaf_intersection_extension':.05,'radius_start_end':([.12,.07]if thin else[.35,.12]),'thin_static_sprig':thin,'retained_original_branch':True})
d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);out=a.output/'model.glb';out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);report={'status':'PRIVATE_BRANCH_CONTINUATION_REQUIRES_SOURCE_CONTACT_AND_VISUAL_GUARDS','model_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'input_sha256':hashlib.sha256(raw).hexdigest(),'continuations':records,'removed_terminal_fixture_vertices':removed,'source_planes_united_forks_and_crown_volume_unchanged':True,'limits':['New short twigs are inferred geometry and unknown gray appearance, pending approval.','Actual native pixels and leaf/wood contacts must be checked after float32 save.','Static source coverage constrains projection; this does not prove bank or terrain clearance.']};(a.output/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(records))

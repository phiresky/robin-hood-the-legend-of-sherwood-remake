"""New inferred branch volumes with local alpha; source vertices move only along native rays."""
import argparse,copy,hashlib,io,json,math,re,struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import minimum_filter
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('field',type=Path);p.add_argument('output',type=Path);p.add_argument('--source-depth-offset',type=float);p.add_argument('--keep-source',action='store_true');p.add_argument('--spray-layout',type=Path);p.add_argument('--clip-inferred-to-source-depth',action='store_true');p.add_argument('--append-sprays',action='store_true');a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=bytearray(raw[28+n:]);oldlen=len(blob)
def arr(i,cols):
 ac=d['accessors'][i];bv=d['bufferViews'][ac['bufferView']];return np.ndarray((ac['count'],cols),dtype='<f4',buffer=blob,offset=bv.get('byteOffset',0)+ac.get('byteOffset',0),strides=(bv.get('byteStride',4*cols),4)).copy()
def add(v,kind,ctype):
 blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(v.tobytes());bi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':v.nbytes});ai=len(d['accessors']);acc={'bufferView':bi,'componentType':ctype,'count':len(v),'type':kind}
 if kind=='VEC3':acc.update(min=v.min(0).tolist(),max=v.max(0).tolist())
 d['accessors'].append(acc);return ai
node=next(x for x in d['nodes']if x.get('name')=='coherent-inferred-interior-UNKNOWN');mesh=d['meshes'][node['mesh']];original_primitives=copy.deepcopy(mesh['primitives']);old=mesh['primitives'][0];ov=arr(old['attributes']['POSITION'],3);ou=arr(old['attributes']['TEXCOORD_0'],2);mat=d['materials'][old['material']];im=d['images'][d['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]['source']];bv=d['bufferViews'][im['bufferView']];rgba=np.array(Image.open(io.BytesIO(blob[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']])).convert('RGBA'));alpha=rgba[:,:,3];guard=minimum_filter(alpha,size=3);patch=alpha[208:272,288:352];s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=np.array([0,-c,s]);clusters=json.loads(a.field.read_text())['clusters'];selected=[]
for row in clusters:
 row=copy.deepcopy(row)
 if row['kind']=='source-supported-lower-lobe':continue
 if row['kind']=='inferred-rear-crown':
  if row['support']>=5:continue
  row['center'][2]+=30;row['radii'][2]*=.9
 selected.append(row)
if a.spray_layout:selected=json.loads(a.spray_layout.read_text())['clusters']
centers=np.array([x['center']for x in selected]);radii=np.array([x['radii']for x in selected]);rng=np.random.default_rng(19032026);points=[];quads=[]
for k,(center,rad)in enumerate(zip(centers,radii)):
 count=int(selected[k].get('leaf_count',650 if selected[k]['kind']=='source-support-crown' else 850))
 for j in range(count):
  normal=rng.normal(size=3);normal/=np.linalg.norm(normal);pos=center+normal*rad*rng.uniform(.25,1)**(1/3)
  if a.spray_layout:
   if j%7==0:spray_center=pos.copy()
   pos=spray_center+rng.normal(size=3)*7
   normal=rng.normal(size=3);normal/=np.linalg.norm(normal)
  axis=np.array([0,0,1])if abs(normal[2])<.9 else np.array([1,0,0]);u=np.cross(normal,axis);u/=np.linalg.norm(u);v=np.cross(normal,u);theta=rng.uniform(0,2*np.pi);u,v=np.cos(theta)*u+np.sin(theta)*v,-np.sin(theta)*u+np.cos(theta)*v;radius=rng.uniform(3,5);quad=np.array([pos+radius*(su*u+sv*v)for su,sv in [(-1,-1),(1,-1),(1,1),(-1,1)]]);quads.append((quad,normal))
source_depth=None
if a.clip_inferred_to_source_depth:
 assert a.keep_source,'Depth clipping requires unchanged source patches'
 static_depth=np.full((960,1408),-np.inf);phase_depth=np.full((14,960,1408),-np.inf)
 for nd in d['nodes']:
  name=nd.get('name','');match=re.fullmatch(r'tree18-source-phase-(\d\d)-lobe-\d\d',name)
  if not(match or name.startswith('Static physical Tree18 static gold lobe')):continue
  for pr in d['meshes'][nd['mesh']]['primitives']:
   if 'observed front' not in d['materials'][pr['material']].get('name',''):continue
   v=arr(pr['attributes']['POSITION'],3);assert len(v)%4==0;v=v.reshape(-1,4,3);center=v.mean(1);sx=np.floor(center[:,0]).astype(int);sy=np.floor(-s*center[:,1]-c*center[:,2]).astype(int);dep=(v@ray).min(1)
   target=phase_depth[int(match[1])]if match else static_depth
   np.maximum.at(target,(sy,sx),dep)
 source_depth=minimum_filter(np.maximum(phase_depth,static_depth[None]).min(0),size=3)-1
clipped_texels=0
tile=18;inner=16;cols=math.ceil(math.sqrt(len(quads)));atlas=np.zeros((cols*tile,cols*tile,4),np.uint8);verts=[];uv=[];faces=[];retained=0
for k,(q,normal)in enumerate(quads):
 gx,gy=np.meshgrid((np.arange(inner)+.5)/inner,(np.arange(inner)+.5)/inner);world=q[0]+gx[:,:,None]*(q[1]-q[0])+gy[:,:,None]*(q[3]-q[0]);sx=np.floor(world[:,:,0]).astype(int);sy=np.floor(-s*world[:,:,1]-c*world[:,:,2]).astype(int);inside=(sx>=0)&(sx<1408)&(sy>=0)&(sy<960);native=np.zeros((inner,inner),bool);native[inside]=guard[sy[inside],sx[inside]]>=128;axis=int(np.argmax(abs(normal)));axes=[i for i in range(3)if i!=axis];local=np.floor(world[:,:,axes]).astype(int)%64;mask=native&(patch[local[:,:,1],local[:,:,0]]>=128)
 if source_depth is not None:
  safe=np.zeros((inner,inner),bool);safe[inside]=(world@ray)[inside]<=source_depth[sy[inside],sx[inside]];clipped_texels+=int((mask&~safe).sum());mask &= safe
 if not mask.any():continue
 x,y=(retained%cols)*tile,(retained//cols)*tile;atlas[y+1:y+17,x+1:x+17,:3]=100;atlas[y+1:y+17,x+1:x+17,3]=mask*255;start=len(verts);verts.extend(np.stack([q[:,0]-437,q[:,2],-q[:,1]-869],1));uv.extend([(x+1,y+1),(x+17,y+1),(x+17,y+17),(x+1,y+17)]);faces.extend([[start,start+1,start+2],[start,start+2,start+3]]);retained+=1
verts=np.array(verts,dtype='<f4');uv=np.array(uv,dtype='<f4')/(cols*tile);faces=np.array(faces,dtype='<u4').reshape(-1);image=Image.fromarray(atlas);buffer=io.BytesIO();image.save(buffer,format='PNG');encoded=buffer.getvalue();blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(encoded);bi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':len(encoded)});ii=len(d['images']);d['images'].append({'bufferView':bi,'mimeType':'image/png','name':'Tree18 locally mapped unknown leaf alpha'});ti=len(d['textures']);d['textures'].append({'source':ii,'sampler':0});mi=len(d['materials']);newmat=copy.deepcopy(mat);newmat['name']='Tree18 local leaf clusters UNKNOWN';newmat['pbrMetallicRoughness']['baseColorTexture']['index']=ti;newmat['doubleSided']=True;d['materials'].append(newmat)
terminal=np.array([[0,2,4],[2,1,4],[1,3,4],[3,0,4],[2,0,5],[1,2,5],[3,1,5],[0,3,5]]);terminalidx=np.concatenate([terminal+i for i in range(0,48,6)]).astype('<u4').reshape(-1);old['attributes']={'POSITION':add(ov[-48:],'VEC3',5126),'TEXCOORD_0':add(ou[-48:],'VEC2',5126)};old['indices']=add(terminalidx,'SCALAR',5125);mesh['primitives']=(original_primitives if a.append_sprays else [old])+[{'attributes':{'POSITION':add(verts,'VEC3',5126),'TEXCOORD_0':add(uv,'VEC2',5126)},'indices':add(faces,'SCALAR',5125),'material':mi}]
changes=[]
for nd in ([] if a.keep_source else d['nodes']):
 name=nd.get('name','')
 if not(name.startswith('Static physical Tree18 static gold lobe')or re.fullmatch(r'tree18-source-phase-\d\d-lobe-\d\d',name)):continue
 for pr in d['meshes'][nd['mesh']]['primitives']:
  v=arr(pr['attributes']['POSITION'],3);xy=np.stack([v[:,0],-s*v[:,1]-c*v[:,2]],1);base=np.stack([xy[:,0],np.zeros(len(v)),-xy[:,1]/c],1);olddepth=(v-base)@ray;dep=np.full(len(v),-np.inf)
  for center,rad in zip(centers,radii):
   vv=(base-center)/rad;dr=ray/rad;aa=dr@dr;bb=2*(vv@dr);cc=(vv*vv).sum(1)-1;disc=bb*bb-4*aa*cc;hit=disc>=0;dep[hit]=np.maximum(dep[hit],(-bb[hit]+np.sqrt(disc[hit]))/(2*aa))
  dep=olddepth+a.source_depth_offset if a.source_depth_offset is not None else np.where(np.isfinite(dep),dep+12,olddepth);vv=(v+(dep-olddepth)[:,None]*ray).astype('<f4');err=float(np.max(np.abs((-s*vv[:,1]-c*vv[:,2])-xy[:,1])));assert err<1e-3;pr['attributes']['POSITION']=add(vv,'VEC3',5126);pr['attributes'].pop('NORMAL',None);changes.append({'node':name,'vertices':len(v),'max_depth_shift':float(np.max(abs(dep-olddepth))),'projection_error':err})
d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);out=a.output/'model.glb';out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);assert blob[:oldlen]==raw[28+n:];(a.output/'receipt.json').write_text(json.dumps({'status':'PRIVATE_NEW_DEPTH_AND_LOCAL_LEAF_CANDIDATE_REQUIRES_GUARDS','input_sha256':hashlib.sha256(raw).hexdigest(),'model_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'clusters':selected,'retained_leaf_quads':retained,'source_depth_clipped_texels':clipped_texels,'atlas_dimensions':list(image.size),'observed_receiver_depth_changes':changes,'source_images_uv_animations_unchanged':True,'source_depth_offset':a.source_depth_offset,'source_receiver_geometry_unchanged':a.keep_source,'spray_layout':str(a.spray_layout) if a.spray_layout else None,'wood_support_geometry_unchanged':True,'append_sprays':a.append_sprays,'limits':['Source-front depth is a new inference; native RGBA/projection, all14phase first hits and contact must be verified.','Local cards clipped conservatively to original native alpha; no final texture synthesis.','New geometry requires grouped approval; not a publication candidate.']},indent=2)+'\n');print({'quads':retained,'model_bytes':out.stat().st_size,'source_receivers_moved':len(changes)})

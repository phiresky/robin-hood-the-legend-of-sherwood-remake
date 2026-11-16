"""Replace the regular foliage lattice with irregular branch-centered leaf masses."""
import argparse, hashlib, json, math, struct
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('field',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
r=a.model.read_bytes();n=struct.unpack_from('<I',r,12)[0];d=json.loads(r[20:20+n]);blob=bytearray(r[28+n:]);oldlen=len(blob)
node=next(x for x in d['nodes']if x.get('name')=='coherent-inferred-interior-UNKNOWN');prim=d['meshes'][node['mesh']]['primitives'][0]
def arr(index,cols):
 ac=d['accessors'][index];v=d['bufferViews'][ac['bufferView']];return np.ndarray((ac['count'],cols),dtype='<f4',buffer=blob,offset=v.get('byteOffset',0)+ac.get('byteOffset',0),strides=(v.get('byteStride',4*cols),4)).copy()
old=arr(prim['attributes']['POSITION'],3);old_uv=arr(prim['attributes']['TEXCOORD_0'],2)
field=json.loads(a.field.read_text());source=field['clusters'];centers=np.array([x['center']for x in source]);radii=np.array([x['radii']for x in source]);s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=np.array([0,-c,s]);rng=np.random.default_rng(18032026)
unit=np.array([[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]);tri=np.array([[0,2,4],[2,1,4],[1,3,4],[3,0,4],[2,0,5],[1,2,5],[3,1,5],[0,3,5]])
# Keep source-front depth authority unchanged; only hidden compact leaf masses differ.
gx=np.arange(180.,650.);gy=np.arange(120.,510.);xx,yy=np.meshgrid(gx,gy);base=np.stack([xx.ravel(),np.zeros(xx.size),-yy.ravel()/c],1);dep=np.full(len(base),-np.inf);fallback=np.zeros(len(base));closest=np.full(len(base),np.inf)
for center,rad in zip(centers,radii):
 v=(base-center)/rad;dr=ray/rad;aa=dr@dr;bb=2*(v@dr);cc=(v*v).sum(1)-1;disc=bb*bb-4*aa*cc;hit=disc>=0;near=cc-bb*bb/(4*aa);better=near<closest;fallback[better]=-bb[better]/(2*aa);closest=np.minimum(closest,near);dep[hit]=np.maximum(dep[hit],(-bb[hit]+np.sqrt(disc[hit]))/(2*aa))
dep[~np.isfinite(dep)]=fallback[~np.isfinite(dep)];depth=gaussian_filter(dep.reshape(xx.shape),sigma=20.,mode='nearest')
verts=[];cluster_evidence=[]
for row in source:
 if row['kind']=='inferred-connected-core':continue
 center=np.array(row['center'],float);rad=np.array(row['radii'],float)*.72
 if row['kind']=='inferred-rear-crown':
  front=next(x for x in source if x['kind']=='source-support-crown' and x['support']==row['support']);center[1]+=45;center[2]=front['center'][2]-10
 for j in range(36):
  direction=rng.normal(size=3);direction/=np.linalg.norm(direction);pos=center+direction*rad*rng.uniform(.15,1)**(1/3)
  q,_=np.linalg.qr(rng.normal(size=(3,3)))
  if np.linalg.det(q)<0:q[:,0]*=-1
  vv=pos+(unit*rng.uniform(9,16,3))@q.T;xy=np.stack([vv[:,0],-s*vv[:,1]-c*vv[:,2]],1);b=np.stack([xy[:,0],np.zeros(6),-xy[:,1]/c],1);dv=(vv-b)@ray;cap=map_coordinates(depth,np.stack([xy[:,1]-gy[0],xy[:,0]-gx[0]]),order=1,mode='nearest')-6;vv-=np.maximum(dv-cap,0)[:,None]*ray
  verts.extend(np.stack([vv[:,0]-437,vv[:,2],-vv[:,1]-869],1))
 cluster_evidence.append({'kind':row['kind'],'support':row['support'],'center':center.tolist(),'radii':rad.tolist(),'leaf_masses':36})
verts=np.vstack([np.asarray(verts),old[-48:]]).astype('<f4');uv=np.stack([(verts[:,0]+437)/1408,(s*(verts[:,2]+869)-c*verts[:,1])/960],1).astype('<f4');uv[-48:]=old_uv[-48:];faces=np.concatenate([tri+i for i in range(0,len(verts),6)]).astype('<u4').reshape(-1)
def add(values,kind,component):
 blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(values.tobytes());bv=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':values.nbytes});ai=len(d['accessors']);ac={'bufferView':bv,'componentType':component,'count':len(values),'type':kind}
 if kind=='VEC3':ac.update(min=values.min(0).tolist(),max=values.max(0).tolist())
 d['accessors'].append(ac);return ai
prim['attributes']={'POSITION':add(verts,'VEC3',5126),'TEXCOORD_0':add(uv,'VEC2',5126)};prim['indices']=add(faces,'SCALAR',5125);d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);target=a.output/'model.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);assert blob[:oldlen]==r[28+n:]
(a.output/'receipt.json').write_text(json.dumps({'status':'PRIVATE_BRANCH_LOBE_REINTERPRETATION','model_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'input_sha256':hashlib.sha256(r).hexdigest(),'source_fronts_wood_materials_images_animations_unchanged':True,'eight_terminal_contact_masses_unchanged':True,'leaf_masses':len(verts)//6,'clusters':cluster_evidence,'rationale':'Regular overlapping voxel lattice made a hanging curtain. Use independent irregular masses around branch-supported lobes. Rear lobes retain a similar height to front supports and extend in depth instead of following the camera ray down toward the ground.','limits':['Inferred arrangement, not new source evidence.','Native source first-hit/alpha, full depth, support and saved views must pass before review.']},indent=2)+'\n')

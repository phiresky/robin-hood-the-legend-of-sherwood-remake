from pathlib import Path
import json,struct,math,hashlib,io,copy,argparse
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns);original_g=ns['g'];original_acc=ns['acc'];raw=(B/'retained-interior-geometry-v8/model.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);binary=raw[28+n:]
def acc(i):
 a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(binary,dtype={5126:'<f4',5123:'<u2',5125:'<u4',5121:'u1'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
p=g['meshes'][0]['primitives'][0];oldp=original_g['meshes'][0]['primitives'][0];base=acc(p['attributes']['POSITION']);idx=acc(p['indices']).astype(int).reshape(-1,3);uv0=acc(p['attributes']['TEXCOORD_0']);own=acc(p['attributes']['COLOR_0'])[:,0];world=ns['world'][0];angle=math.radians(35);atlas=np.repeat(np.repeat(ns['textures'][0],4,axis=0),4,axis=1);ah,aw=atlas.shape[:2];O=B/'source-only-atlas-v20';O.mkdir(exist_ok=True);attribution=json.loads((B/'static-background-scope-v3/scope.json').read_text());parser=argparse.ArgumentParser();parser.add_argument('--phase',type=int);args=parser.parse_args();summary=[]
def project(pos):
 v=(np.c_[pos,np.ones(len(pos))]@world.T)[:,:3];return np.c_[v[:,0]-594,v[:,2]*math.sin(angle)-v[:,1]*math.cos(angle)-659]
for phase in ([args.phase]if args.phase is not None else range(14)):
 pose=base+(acc(p['targets'][phase-1]['POSITION'])if phase else 0);xy=project(pose);uv=uv0.copy();oldcount=len(original_acc(oldp['attributes']['POSITION']));original_idx=original_acc(oldp['indices']).astype(int).reshape(-1,3);edge_tri={}
 for tri in original_idx:
  for a,b in zip(tri,np.roll(tri,-1)):edge_tri.setdefault(tuple(sorted([int(a),int(b)])),tri)
 for offset in range(len(original_idx),len(idx),2):
  b,a,ao=idx[offset];bo=idx[offset+1,2];tri=edge_tri[tuple(sorted([int(a),int(b)]))];t=xy[tri];matrix=np.array([t[1]-t[0],t[2]-t[0]]).T;bc=np.linalg.solve(matrix,(xy[[ao,bo]]-t[0]).T).T;uv[[ao,bo]]=uv0[tri[0]]+bc[:,0,None]*(uv0[tri[1]]-uv0[tri[0]])+bc[:,1,None]*(uv0[tri[2]]-uv0[tri[0]])
 assert np.array_equal(uv[:oldcount],original_acc(oldp['attributes']['TEXCOORD_0']))
 maxconflict=0
 # This atlas accepts only independent animated source RGBA; static background is never painted onto the source front.
 native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));native_domain=native[:,:,3]>0;desired=native.copy();static=[]
 for row in attribution['rows']:
  if row['phase']!=phase:continue
  for q in row['points']:
   assert q['independent_contributor']=='background';x,y=q['xy'];assert not native_domain[y,x];static.append(q)
 allowed=native_domain|(desired[:,:,3]>0);wanted={};blocked=set();coverage=np.zeros(native_domain.shape,bool)
 for tri,t in zip(idx,xy[idx]):
  a,b,c=t;ab=b-a;ac=c-a;det=ab[0]*ac[1]-ab[1]*ac[0]
  if det>=-1e-12:continue
  lo=np.maximum(np.ceil(t.min(0)-.5).astype(int),[0,0]);hi=np.minimum(np.floor(t.max(0)-.5).astype(int),[367,356])
  if np.any(hi<lo):continue
  ys,xs=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1];x=xs.ravel();y=ys.ravel();q=np.c_[x+.5,y+.5]-a;u=(q[:,0]*ac[1]-q[:,1]*ac[0])/det;v=(ab[0]*q[:,1]-ab[1]*q[:,0])/det;inside=(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8);x=x[inside];y=y[inside];u=u[inside];v=v[inside];st=uv[tri[0]]+u[:,None]*(uv[tri[1]]-uv[tri[0]])+v[:,None]*(uv[tri[2]]-uv[tri[0]]);tx=np.clip(np.floor(st[:,0]*aw).astype(int),0,aw-1);ty=np.clip(np.floor(st[:,1]*ah).astype(int),0,ah-1);ownership=own[tri[0]]+u*(own[tri[1]]-own[tri[0]])+v*(own[tri[2]]-own[tri[0]]);coverage[y,x]=True
  for px,py,ix,iy,owner in zip(x,y,tx,ty,ownership):
   keys=[int(max(0,min(iy+dy,ah-1))*aw+max(0,min(ix+dx,aw-1)))for dy in [-1,0,1]for dx in [-1,0,1]]
   if not allowed[py,px]or owner<.999:blocked.update(keys)
   else:
    color=tuple(int(z)for z in desired[py,px])
    for key in keys:wanted.setdefault(key,set()).add(color)
 candidate=atlas.copy();changed=[];conflicts=[]
 for key,colors in wanted.items():
  if key in blocked:continue
  if len(colors)!=1:conflicts.append(key);continue
  iy,ix=divmod(key,aw);color=next(iter(colors))
  if tuple(candidate[iy,ix])!=color:candidate[iy,ix]=color;changed.append(key)
 stream=io.BytesIO();Image.fromarray(candidate).save(stream,format='PNG');payload=stream.getvalue();(O/f'phase-{phase:02}-observed-front.png').write_bytes(payload);doc=copy.deepcopy(g);data=bytearray(binary)
 def append(data_bytes):
  data.extend(b'\0'*((-len(data))%4));offset=len(data);data.extend(data_bytes);view=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':len(data_bytes)});return view
 view=append(np.asarray(uv,dtype='<f4').tobytes());ai=len(doc['accessors']);doc['accessors'].append({'bufferView':view,'componentType':5126,'count':len(uv),'type':'VEC2'});doc['meshes'][0]['primitives'][0]['attributes']['TEXCOORD_0']=ai;doc['images'][0]['bufferView']=append(payload);doc['buffers'][0]['byteLength']=len(data);data.extend(b'\0'*((-len(data))%4));js=json.dumps(doc,separators=(',',':')).encode();js+=b' '*((-len(js))%4);model=struct.pack('<III',0x46546c67,2,28+len(js)+len(data))+struct.pack('<II',len(js),0x4e4f534a)+js+struct.pack('<II',len(data),0x004e4942)+data;(O/f'phase-{phase:02}.glb').write_bytes(model);row={'phase':phase,'sha256':hashlib.sha256(model).hexdigest(),'native_front_geometry_missing':int((native_domain&~coverage).sum()),'static_front_geometry_missing':[[int(x),int(y)]for y,x in np.argwhere(allowed&~native_domain&~coverage)],'uv_shared_vertex_max_disagreement':maxconflict,'changed_texels':len(changed),'conflicting_texels':len(conflicts),'blocked_requested_texels':len(set(wanted)&blocked),'native_owner_mask':'Unchanged independent native source1 alpha.','static_background_scope':static};(O/f'phase-{phase:02}-construction.json').write_text(json.dumps(row,indent=2)+'\n');np.save(O/f'phase-{phase:02}-desired.npy',desired);print({k:v for k,v in row.items()if k!='static_background_scope'},flush=True);summary.append(row)

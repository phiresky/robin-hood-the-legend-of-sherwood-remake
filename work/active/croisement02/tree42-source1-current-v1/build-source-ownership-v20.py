from pathlib import Path
import json,struct,hashlib,math,copy
import numpy as np
from scipy.spatial.transform import Rotation
B=Path(__file__).resolve().parent
ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns)
O=B/'source-ownership-v20';O.mkdir(exist_ok=True)
rows=[]
for phase in range(14):
 raw=(B/f'observed-front-subdivision-v19/phase-{phase:02}.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+n]);blob=raw[28+n:];data=bytearray(blob)
 def acc(i):
  a=g['accessors'][i];v=g['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)
 def append(payload):
  data.extend(b'\0'*((-len(data))%4));off=len(data);data.extend(payload);vi=len(g['bufferViews']);g['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':len(payload)});return vi
 def accessor(a):
  a=np.asarray(a,dtype='<f4');vi=append(a.tobytes());ai=len(g['accessors']);g['accessors'].append({'bufferView':vi,'componentType':5126,'count':len(a),'type':'VEC3','min':a.min(0).tolist(),'max':a.max(0).tolist()});return ai
 # Background synthesis never changes source-front alpha. The receiver remains a separate unresolved scope.
 image=(B/f'source-only-atlas-v20/phase-{phase:02}-observed-front.png').read_bytes();g['images'][0]['bufferView']=append(image)
 p=g['meshes'][0]['primitives'][2];base=acc(p['attributes']['POSITION']);idx=acc(p['indices']).astype(int).reshape(-1,3);vertices=np.unique(idx[[3246,3247]]);unique,inverse=np.unique(base[vertices],axis=0,return_inverse=True);assert len(unique)==4
 local_ray=np.linalg.inv(ns['world'][0][:3,:3])@np.array([0,math.sin(math.radians(35)),math.cos(math.radians(35))]);t=base[idx[3246]];normal=np.cross(t[1]-t[0],t[2]-t[0]);normal/=np.linalg.norm(normal);basecos=float(normal@local_ray);motions=[]
 # One connected card, fixed indices/UVs. All poses use the same shape-preserving orientation rule.
 for k,target in enumerate(p['targets']):
  delta=acc(target['POSITION']);pose=base+delta;current=np.array([pose[vertices[inverse==i]].mean(0)for i in range(4)]);X=unique-unique.mean(0);center=current.mean(0);Y=current-center;U,_,Vt=np.linalg.svd(X.T@Y);D=np.eye(3);D[2,2]=np.linalg.det(Vt.T@U.T);R=Vt.T@D@U.T;trans=R@normal;now=math.asin(np.clip(trans@local_ray,-1,1));limit=math.asin(np.clip(basecos,-1,1));angle=max(0,now-limit)
  if angle:
   axis=np.cross(trans,local_ray);axis/=np.linalg.norm(axis);R=Rotation.from_rotvec(-axis*angle).as_matrix()@R
  revised=X@R.T+center;change=revised[inverse]-pose[vertices];delta[vertices]+=change;target['POSITION']=accessor(delta)
  normals=acc(p['attributes']['NORMAL']);dn=acc(target['NORMAL'])if 'NORMAL'in target else np.zeros_like(normals);dn[vertices]=normals[vertices]@R.T-normals[vertices];target['NORMAL']=accessor(dn)
  motions.append({'pose':k+1,'orientation_degrees':math.degrees(angle),'maximum_displacement':float(np.linalg.norm(change,axis=1).max()),'pairwise_shape_error':float(np.abs(np.linalg.norm(X[:,None]-X[None,:],axis=2)-np.linalg.norm(revised[:,None]-revised[None,:],axis=2)).max())})
 g['buffers'][0]['byteLength']=len(data);data.extend(b'\0'*((-len(data))%4));j=json.dumps(g,separators=(',',':')).encode();j+=b' '*((-len(j))%4);out=struct.pack('<III',0x46546c67,2,28+len(j)+len(data))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(data),0x004e4942)+data;(O/f'phase-{phase:02}.glb').write_bytes(out);rows.append({'phase':phase,'sha256':hashlib.sha256(out).hexdigest(),'input_sha256':hashlib.sha256(raw).hexdigest(),'source_atlas_sha256':hashlib.sha256(image).hexdigest(),'motions':motions})
(O/'construction.json').write_text(json.dumps({'status':'PRIVATE_CPU_CANDIDATE_NOT_REVIEWED','scope':'Independent source-only appearance, front-only conforming subdivision retained, one inferred backing card rigid shape and original facing margin restored over all poses. Background receiver integration remains unresolved.','preserved':['Front1739 geometry and UV unchanged','All wood unchanged','All inferred-back indices/UV/images unchanged','No phase-specific tessellation or per-pixel geometry fitting','Base pose geometry unchanged'],'phases':rows},indent=2)+'\n');print('Saved14 private models')

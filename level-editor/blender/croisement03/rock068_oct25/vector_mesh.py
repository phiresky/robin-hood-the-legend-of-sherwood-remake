"""Remesh source-domain front/back and continuous vector closures; private geometry diagnostic."""
from pathlib import Path
import json,sys,struct,subprocess,hashlib,numpy as np
from scipy.interpolate import LinearNDInterpolator,NearestNDInterpolator
from matplotlib.path import Path as PolyPath
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'vector-domain-v9';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
src=D/'broad-facets-v8/model.glb';doc,buf=glbio.load(src);raw=src.read_bytes();n=struct.unpack_from('<I',raw,12)[0];binary=bytearray(raw[28+n:]);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));contours=json.loads((O/'contours.json').read_text());reports=[]
def append(a,kind):
 a=np.ascontiguousarray(a,dtype='<u4' if kind=='SCALAR' else '<f4')
 while len(binary)%4:binary.append(0)
 vi=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':a.nbytes});binary.extend(a.tobytes());ai=len(doc['accessors']);item={'bufferView':vi,'componentType':5125 if kind=='SCALAR' else 5126,'count':len(a),'type':kind}
 if kind=='VEC3':item.update(min=a.min(0).tolist(),max=a.max(0).tolist())
 doc['accessors'].append(item);return ai
for name in ['building-068','building-069']:
 mesh=next(m for m in doc['meshes'] if m['name']==name);front=mesh['primitives'][0];v=glbio.accessor(doc,buf,front['attributes']['POSITION']).astype(float);xy=np.c_[v[:,0]+239,(1500-v[:,1])*S-v[:,2]*C];uv=glbio.accessor(doc,buf,front['attributes']['TEXCOORD_0']);affine=np.linalg.lstsq(np.c_[xy,np.ones(len(xy))],uv,rcond=None)[0];assert np.max(np.abs(np.c_[xy,np.ones(len(xy))]@affine-uv))<1e-5
 heights=v[:,2]*C;interp=LinearNDInterpolator(xy,heights);nearest=NearestNDInterpolator(xy,heights)
 loops=[np.array(x) for x in contours[name]['loops']];areas=[.5*np.sum(p[:,0]*np.roll(p,-1,axis=0)[:,1]-p[:,1]*np.roll(p,-1,axis=0)[:,0]) for p in loops];groups=[]
 for i,p in enumerate(loops):
  if areas[i]>0:groups.append([p]+[q for j,q in enumerate(loops) if areas[j]<0 and PolyPath(p).contains_point(q.mean(0))])
 allpos=[];alluv=[];allfront=[];allback=[]
 for group in groups:
  coords=np.concatenate(group);holes=np.cumsum([len(p) for p in group])[:-1].tolist();script="import {Earcut} from "+json.dumps((WT/'level-editor/app/node_modules/three/src/extras/Earcut.js').as_uri())+";let a=JSON.parse(process.argv[1]); console.log(JSON.stringify(Earcut.triangulate(a.coords,a.holes,2)));";tri=np.array(json.loads(subprocess.run(['node','--input-type=module','-e',script,json.dumps({'coords':coords.ravel().tolist(),'holes':holes})],check=True,capture_output=True,text=True).stdout)).reshape(-1,3)
  points=coords.tolist()
  for _ in range(3):
   edge={};new=[]
   def mid(a,b):
    k=tuple(sorted((int(a),int(b))))
    if k not in edge:edge[k]=len(points);points.append(((np.array(points[a])+points[b])/2).tolist())
    return edge[k]
   for a,b,c in tri:
    ab=mid(a,b);bc=mid(b,c);ca=mid(c,a);new.extend([[a,ab,ca],[ab,b,bc],[ca,bc,c],[ab,bc,ca]])
   tri=np.array(new)
  p=np.array(points);h=np.asarray(interp(p));bad=~np.isfinite(h);h[bad]=nearest(p[bad]);h=np.maximum(h,0);h[h<1e-5]=0
  # Rear plane follows coarse footprint envelope; independent of raster columns.
  if name=='building-068':
   desc=json.loads((D/'canonical-context/3d-assets/croisement03/croisement03-group-068/asset.json').read_text());part=next(t for t in desc['parts'] if t['node']==name);poly=np.array([[t['x']+239,t['y']+860.3646545265691] for t in part['obstacle_local_game']['points']]);rear=[]
   for xx,yy in p:
    xx=np.clip(xx,poly[:,0].min()+1e-4,poly[:,0].max()-1e-4);cross=[]
    for a,b in zip(poly,np.roll(poly,-1,axis=0)):
     if abs(a[0]-b[0])<1e-8:continue
     q=(xx-a[0])/(b[0]-a[0])
     if 0<=q<=1:cross.append(a[1]+q*(b[1]-a[1]))
    rear.append(max(0,(min(cross)+20-yy)/1.3))
   back=np.minimum(rear,h*.995)
  else:back=np.zeros(len(h))
  pos=lambda height:np.c_[p[:,0]-239,1500-(p[:,1]+height)/S,height/C]
  positions=np.vstack([pos(h),pos(back)]);tex=np.c_[np.vstack([p,p]),np.ones(2*len(p))]@affine;n=len(p);f=tri.copy();bb=tri[:,::-1]+n
  # Front and rear winding follows the saved source-facing mesh orientation.
  a,b,c=positions[f[0]];normal=np.cross(b-a,c-a)
  if np.dot(normal,np.array([0,-S,C]))<0:f=f[:,::-1];bb=bb[:,::-1]
  counts={}
  for t in f:
   for a,b in zip(t,np.roll(t,-1)):
    key=tuple(sorted((int(a),int(b))));counts.setdefault(key,[]).append((int(a),int(b)))
  sides=[]
  for edges in counts.values():
   if len(edges)==1:
    a,b=edges[0];sides.extend([[b,a,a+n],[b,a+n,b+n]])
  offset=len(allpos);allpos.extend(positions);alluv.extend(tex);allfront.extend(f+offset);allback.extend(np.vstack([bb,np.array(sides)])+offset)
 positions=np.array(allpos);tex=np.array(alluv);f=np.array(allfront);bb=np.array(allback)
 # Collapse physically identical ground rim vertices and remove resulting zero-area faces.
 keys=np.round(positions,6);_,idx,inverse=np.unique(keys,axis=0,return_index=True,return_inverse=True);positions=positions[idx];tex=tex[idx];f=inverse[f];bb=inverse[bb]
 def valid(t):
  q=positions[t];return t[np.linalg.norm(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1)>1e-8]
 f=valid(f);bb=valid(bb);flatf=np.all(positions[f,2]<1e-6,axis=1);receiver=f[flatf];flatkeys={tuple(sorted(t)) for t in receiver};flatb=np.array([tuple(sorted(t)) in flatkeys for t in bb]);f=f[~flatf];bb=bb[~flatb];pa=append(positions,'VEC3');ua=append(tex,'VEC2');mesh['primitives']=[{'attributes':{'POSITION':pa,'TEXCOORD_0':ua},'indices':append(f.ravel(),'SCALAR'),'material':front['material'],'mode':4},{'attributes':{'POSITION':pa},'indices':append(bb.ravel(),'SCALAR'),'material':mesh['primitives'][1]['material'],'mode':4}];
 if len(receiver):
  receiver_mesh=next(m for m in doc['meshes'] if m['name']==name+' source-ground receiver');receiver_mesh['primitives'].append({'attributes':{'POSITION':pa,'TEXCOORD_0':ua},'indices':append(receiver.ravel(),'SCALAR'),'material':front['material'],'mode':4})
 reports.append({'name':name,'vertices':len(positions),'front_triangles':len(f),'hidden_triangles':len(bb)})
doc['buffers'][0]['byteLength']=len(binary);j=json.dumps(doc,separators=(',',':')).encode();j+=b' '*(-len(j)%4);(O/'model.glb').write_bytes(struct.pack('<4sII',b'glTF',2,28+len(j)+len(binary))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(binary),0x004e4942)+binary);(O/'mesh-report.json').write_text(json.dumps({'status':'UNREVIEWED_VECTOR_BOUNDARY_DIAGNOSTIC','models':reports,'model_sha256':hashlib.sha256((O/'model.glb').read_bytes()).hexdigest()},indent=2)+'\n');print(reports)

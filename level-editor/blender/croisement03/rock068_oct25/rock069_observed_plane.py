"""Complete rock69 as a ray-monotone solid behind its observed side face and exact neighboring surfaces."""
from pathlib import Path
import json,sys,struct,hashlib,numpy as np,contourpy
from scipy.spatial import ConvexHull
from scipy.interpolate import LinearNDInterpolator,NearestNDInterpolator
from scipy.ndimage import label
from matplotlib.path import Path as Poly
from constrained_regions import triangulate
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';D=B/'rock068-repair-oct25-v1';O=D/'rock069-plane-v26';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
src=D/'coarse-rear-v13/model.glb';d,b=glbio.load(src);raw=src.read_bytes();jn=struct.unpack_from('<I',raw,12)[0];binary=bytearray(raw[28+jn:]);S=np.sin(np.deg2rad(35));C=np.cos(np.deg2rad(35));mesh=next(m for m in d['meshes'] if m['name']=='building-069');front=mesh['primitives'][0];allv=glbio.accessor(d,b,front['attributes']['POSITION']);inds=np.unique(glbio.accessor(d,b,front['indices']));v=allv[inds].astype(float);xy=np.c_[v[:,0]+239,(1500-v[:,1])*S-v[:,2]*C];uv=glbio.accessor(d,b,front['attributes']['TEXCOORD_0'])[inds];affine=np.linalg.lstsq(np.c_[xy,np.ones(len(xy))],uv,rcond=None)[0];interp=LinearNDInterpolator(xy,v[:,2]*C);near=NearestNDInterpolator(xy,v[:,2]*C)
z=np.load(O/'occluders.npz');x0,y0,w,hh=z['rect'];yy,xx=np.indices((hh,w));samples=np.c_[(xx+x0+.5).ravel(),(yy+y0+.5).ravel()];observed_loop=np.array(json.loads((D/'vector-simple-v11/contours.json').read_text())['building-069']['loops'][0]);observed=Poly(observed_loop).contains_points(samples).reshape(hh,w);desc=json.loads((D/'canonical-context/3d-assets/croisement03/croisement03-group-068/asset.json').read_text());part=next(p for p in desc['parts'] if p['node']=='building-069');foot=np.array([[p['x']+239,p['y']+860.3646545265691] for p in part['obstacle_local_game']['points']]);allxy=np.vstack([observed_loop,foot]);hull=allxy[ConvexHull(allxy).vertices];in_hull=Poly(hull).contains_points(samples).reshape(hh,w);allowed=observed|(in_hull&(z['owner']>=0)&(z['height']>.15));labels,nlabels=label(allowed);touched=np.unique(labels[observed]);allowed=np.isin(labels,touched[touched>0]);loops=contourpy.contour_generator(x=np.arange(w)+x0+.5,y=np.arange(hh)+y0+.5,z=allowed.astype(float)).lines(.5);domain=[]
for loop in loops:
 p=loop[:-1];u=p-np.roll(p,1,axis=0);vv=np.roll(p,-1,axis=0)-p;domain.append(p[abs(u[:,0]*vv[:,1]-u[:,1]*vv[:,0])>1e-9])
p,f=triangulate(domain,[observed_loop]);known=Poly(observed_loop).contains_points(p,radius=1e-7);h=np.asarray(interp(p));bad=~np.isfinite(h);h[bad]=near(p[bad]);ix=np.clip(np.floor(p[:,0]-x0).astype(int),0,w-1);iy=np.clip(np.floor(p[:,1]-y0).astype(int),0,hh-1);limit=z['height'][iy,ix];inferred=np.maximum(0,np.minimum(40,limit-.1));inferred[~np.isfinite(inferred)]=0;plane=(p-np.array([170.5,864.0]))@np.array([0.46532551,-0.81947858]);h=np.maximum(0,np.where(known,plane,inferred));top=np.c_[p[:,0]-239,1500-(p[:,1]+h)/S,h/C];rear=[]
for xx,yy in p:
 xx=np.clip(xx,foot[:,0].min()+1e-4,foot[:,0].max()-1e-4);cross=[]
 for aa,ab in zip(foot,np.roll(foot,-1,axis=0)):
  if abs(aa[0]-ab[0])<1e-9:continue
  u=(xx-aa[0])/(ab[0]-aa[0])
  if 0<=u<=1:cross.append(aa[1]+u*(ab[1]-aa[1]))
 rear.append(max(0,(min(cross)-yy)/1.5))
back=np.minimum(rear,np.maximum(0,h-.5));bottom=np.c_[p[:,0]-239,1500-(p[:,1]+back)/S,back/C];positions=np.vstack([top,bottom]);tex=np.c_[np.vstack([p,p]),np.ones(2*len(p))]@affine;n=len(p)
# Positive projected triangles have the wrong source-facing normal in map coordinates.
f=f[:,::-1];flat=np.all(h[f]<1e-7,axis=1);f=f[~flat];known_face=Poly(observed_loop).contains_points(p[f].mean(1));source_faces=f[known_face];hidden=[*f[~known_face],*(f[:,::-1]+n)];edges={}
for t in f:
 for a,c in zip(t,np.roll(t,-1)):edges.setdefault(tuple(sorted((int(a),int(c)))),[]).append((int(a),int(c)))
for e in edges.values():
 if len(e)==1:
  a,c=e[0];hidden.extend([[c,a,a+n],[c,a+n,c+n]])
hidden=np.array(hidden);_,idx,inv=np.unique(np.round(positions,6),axis=0,return_index=True,return_inverse=True);positions=positions[idx];tex=tex[idx];source_faces=inv[source_faces];hidden=inv[hidden]
def clean(f):
 q=positions[f];return f[np.linalg.norm(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1)>1e-8]
source_faces=clean(source_faces);hidden=clean(hidden)
def append(a,kind):
 a=np.ascontiguousarray(a,dtype='<u4' if kind=='SCALAR' else '<f4')
 while len(binary)%4:binary.append(0)
 vi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':len(binary),'byteLength':a.nbytes});binary.extend(a.tobytes());ai=len(d['accessors']);r={'bufferView':vi,'componentType':5125 if kind=='SCALAR' else 5126,'count':len(a),'type':kind}
 if kind=='VEC3':r.update(min=a.min(0).tolist(),max=a.max(0).tolist())
 d['accessors'].append(r);return ai
pa=append(positions,'VEC3');ua=append(tex,'VEC2');mesh['primitives']=[{'attributes':{'POSITION':pa,'TEXCOORD_0':ua},'indices':append(source_faces.ravel(),'SCALAR'),'material':front['material'],'mode':4},{'attributes':{'POSITION':pa},'indices':append(hidden.ravel(),'SCALAR'),'material':mesh['primitives'][1]['material'],'mode':4}];d['buffers'][0]['byteLength']=len(binary);j=json.dumps(d,separators=(',',':')).encode();j+=b' '*(-len(j)%4);(O/'model.glb').write_bytes(struct.pack('<4sII',b'glTF',2,28+len(j)+len(binary))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(binary),0x004e4942)+binary);report={'status':'UNREVIEWED_PROPER_SOLID_DIAGNOSTIC','known_pixels':int(observed.sum()),'inferred_projection_pixels':int((allowed&~observed).sum()),'vertices':len(positions),'source_faces':len(source_faces),'hidden_faces':len(hidden),'method':'Observed strip is a side of a single ray-monotone closed solid. Inferred volume stays below actual neighboring source-camera surfaces; no front-to-ground annular zipper.','model_sha256':hashlib.sha256((O/'model.glb').read_bytes()).hexdigest()};(O/'mesh-report.json').write_text(json.dumps(report,indent=2)+'\n');print(report)

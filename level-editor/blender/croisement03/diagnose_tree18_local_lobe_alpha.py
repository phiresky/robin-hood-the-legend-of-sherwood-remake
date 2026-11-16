"""Compare saved projected alpha with world-scale alpha on one unchanged hidden lobe."""
import argparse,hashlib,io,json,math,struct,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
R=Path(__file__).resolve().parents[3];sys.path.insert(0,str(R/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);p.add_argument('--pool',type=Path,required=True);p.add_argument('--uncapped-field',type=Path);a=p.parse_args()
raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=raw[28+n:]
def arr(i):
 ac=d['accessors'][i];v=d['bufferViews'][ac['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4'}[ac['componentType']]);w={'VEC3':3,'VEC2':2,'SCALAR':1}[ac['type']];return np.ndarray((ac['count'],w),dtype=dt,buffer=blob,offset=v.get('byteOffset',0)+ac.get('byteOffset',0),strides=(v.get('byteStride',dt.itemsize*w),dt.itemsize)).copy()
node=next(x for x in d['nodes']if x.get('name')=='coherent-inferred-interior-UNKNOWN');pr=d['meshes'][node['mesh']]['primitives'][0];allv=arr(pr['attributes']['POSITION']);alluv=arr(pr['attributes']['TEXCOORD_0']);allf=arr(pr['indices']).reshape(-1,3)
# Exact support00 stage1 lobe, unchanged from saved V18.
verts=allv[314:628];uv=alluv[314:628];faces=allf[624:1248]-314;assert faces.min()==0 and faces.max()==313
mat=d['materials'][pr['material']];im=d['images'][d['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]['source']];bv=d['bufferViews'][im['bufferView']];rgba=np.array(Image.open(io.BytesIO(blob[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']])).convert('RGBA'));alpha=rgba[:,:,3];h,w=alpha.shape
patch=alpha[208:272,288:352];assert patch.shape==(64,64) and 0<np.count_nonzero(patch)<patch.size
if a.uncapped_field:
 clusters=json.loads(a.uncapped_field.read_text())['clusters'];lobe=next(x for x in clusters if x['kind']=='inferred-rear-crown' and x['support']==0);cp=np.array(lobe['center']);radius=np.array(lobe['radii']);v=[cp+[0,0,radius[2]]]
 for ring in range(1,14):
  phi=np.pi*ring/14
  for sector in range(24):
   theta=2*np.pi*sector/24;v.append(cp+radius*np.array([np.sin(phi)*np.cos(theta),np.sin(phi)*np.sin(theta),np.cos(phi)]))
 v.append(cp-[0,0,radius[2]]);v=np.array(v);verts=np.stack([v[:,0]-437,v[:,2],-v[:,1]-869],1);uv=np.stack([(verts[:,0]+437)/1408,(math.sin(math.radians(35))*(verts[:,2]+869)-math.cos(math.radians(35))*verts[:,1])/960],1)
baseverts,baseuv,basefaces=verts.copy(),uv.copy(),faces.copy()
size=320;center=(verts.min(0)+verts.max(0))/2;scale=float(np.max(verts.max(0)-verts.min(0)))*1.3;rows=[]
acquire(directory=a.pool)
try:
 a.output.mkdir(parents=True,exist_ok=False)
 for mode in ['projected','local-world-alpha','local-only-unsafe','small-leaf-clusters','volume-leaf-clusters']:
  verts,uv,faces=baseverts,baseuv,basefaces
  if mode in ['small-leaf-clusters','volume-leaf-clusters']:
   rng=np.random.default_rng(18032026);vv=[];ff=[];tri=baseverts[basefaces];areas=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1);prob=areas/areas.sum()
   for selected in rng.choice(len(tri),1400 if mode=='volume-leaf-clusters' else 700,p=prob):
    t=tri[selected];bary=rng.dirichlet([1,1,1]);pos=bary@t
    if mode=='volume-leaf-clusters':pos=center+(pos-center)*rng.uniform(.15,1)**(1/3)
    normal=np.cross(t[1]-t[0],t[2]-t[0]);normal/=np.linalg.norm(normal);u=t[1]-t[0];u/=np.linalg.norm(u);v=np.cross(normal,u);angle=rng.uniform(0,2*np.pi);u,v=np.cos(angle)*u+np.sin(angle)*v,-np.sin(angle)*u+np.cos(angle)*v;radius=rng.uniform(3,5);start=len(vv);vv.extend([pos+radius*(su*u+sv*v)for su,sv in [(-1,-1),(1,-1),(1,1),(-1,1)]]);ff.extend([[start,start+1,start+2],[start,start+2,start+3]])
   verts=np.asarray(vv);faces=np.asarray(ff);uv=np.stack([(verts[:,0]+437)/1408,(math.sin(math.radians(35))*(verts[:,2]+869)-math.cos(math.radians(35))*verts[:,1])/960],1)
  for angle in [0,90,180]:
   az=math.radians(angle);e=math.radians(35);direction=np.array([math.sin(az)*math.cos(e),math.sin(e),math.cos(az)*math.cos(e)]);right=np.cross(np.array([0,1,0]),direction);right/=np.linalg.norm(right);up=np.cross(direction,right);pp=np.stack([(verts-center)@right,(verts-center)@up],1)*size/scale+size/2;depth=(verts-center)@direction;zbuf=np.full((size,size),-np.inf);rgb=np.zeros((size,size,3),np.uint8);rgb[:]=[17,43,59]
   for face in faces:
    xy=pp[face];lo=np.maximum(np.floor(xy.min(0)).astype(int),0);hi=np.minimum(np.ceil(xy.max(0)).astype(int),size-1)
    if np.any(hi<lo):continue
    xx,yy=np.meshgrid(np.arange(lo[0],hi[0]+1)+.5,np.arange(lo[1],hi[1]+1)+.5);q=np.stack([xx.ravel(),yy.ravel()],1);v0=xy[1]-xy[0];v1=xy[2]-xy[0];det=v0[0]*v1[1]-v0[1]*v1[0]
    if abs(det)<1e-9:continue
    rel=q-xy[0];b=(rel[:,0]*v1[1]-rel[:,1]*v1[0])/det;c=(v0[0]*rel[:,1]-v0[1]*rel[:,0])/det;weights=np.stack([1-b-c,b,c],1);inside=(weights>=-1e-8).all(1);tx=weights@uv[face];samples=alpha[np.clip((tx[:,1]*h).astype(int),0,h-1),np.clip((tx[:,0]*w).astype(int),0,w-1)]>=128
    normal=np.cross(verts[face[1]]-verts[face[0]],verts[face[2]]-verts[face[0]]);normal/=np.linalg.norm(normal)
    if mode in ['local-world-alpha','local-only-unsafe','small-leaf-clusters','volume-leaf-clusters']:
     world=weights@verts[face];axis=int(np.argmax(abs(normal)));axes=[i for i in range(3)if i!=axis];coords=np.floor(world[:,axes]).astype(int)%64;local=patch[coords[:,1],coords[:,0]]>=128;samples=local if mode=='local-only-unsafe' else samples&local
    zi=weights@depth[face];xi=xx.ravel().astype(int);yi=yy.ravel().astype(int);keep=inside&samples&(zi>zbuf[yi,xi]);zbuf[yi[keep],xi[keep]]=zi[keep];light=.4+.6*abs(normal@np.array([-.3,.8,.52]));rgb[yi[keep],xi[keep]]=np.array([150,174,185])*light
   out=Image.fromarray(rgb[::-1]);out.save(a.output/f'{mode}-{angle:03}.png');rows.append({'mode':mode,'angle':angle,'opaque_pixels':int(np.isfinite(zbuf).sum())})
 sheet=Image.new('RGB',(size*3,size*5+120),(17,43,59));draw=ImageDraw.Draw(sheet)
 for j,mode in enumerate(['projected','local-world-alpha','local-only-unsafe','small-leaf-clusters','volume-leaf-clusters']):
  draw.text((5,j*(size+24)+4),mode+' (native / side / rear)',fill='white')
  for i,angle in enumerate([0,90,180]):sheet.paste(Image.open(a.output/f'{mode}-{angle:03}.png'),(i*size,j*(size+24)+24))
 sheet.save(a.output/'comparison.png');(a.output/'receipt.json').write_text(json.dumps({'status':'LOCAL_ALPHA_DIAGNOSTIC_NOT_ASSET_REVISION','model_sha256':hashlib.sha256(raw).hexdigest(),'lobe':'support00 stage1, exact saved314vertices624triangles; small-leaf-clusters diagnostic samples700 short3–5world radius cards on that unchanged surface','local_alpha_source':'Own Tree18 embedded ownership alpha crop288,208,352,272; one texel per world unit, dominant face-axis mapping','source_projection_alpha_retained_as_gate':'Only projected/local-world-alpha; local-only-unsafe deliberately removes it to isolate the cause','changes':'Local diagnostic alpha plus optional uncapped inferred ellipsoid; no saved asset/source changes','uncapped_field':str(a.uncapped_field) if a.uncapped_field else None,'rows':rows,'limits':['Standalone lobe does not certify whole-tree native preservation or foliage connections.','Local world-axis seams and repetition require review.','Only the two permitted Leicester assets inform construction; no other tree references.']},indent=2)+'\n')
finally:release()

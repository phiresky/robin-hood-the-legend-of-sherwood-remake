from pathlib import Path
import json,math,struct,io
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;ns={'__file__':str(B/'classify-rays.py')};exec((B/'classify-rays.py').read_text().split('rows=[]\nfor phase')[0],ns);g=ns['g'];acc=ns['acc'];angle=math.radians(35);O=B/'coherent-owner-body-v25-cpu-audit';O.mkdir(exist_ok=True)
def raster(phase,changed):
 image=np.zeros((357,368,4),np.uint8);z=np.full((357,368),-np.inf);owner=np.full((357,368),-1,int);delta=np.zeros((1,3))
 if changed:
  raw=(B/f'coherent-owner-body-v25/phase-{phase:02}.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];saved=json.loads(raw[20:20+n]);blob=raw[28+n:]
  def savedacc(i):
   a=saved['accessors'][i];v=saved['bufferViews'][a['bufferView']];return np.frombuffer(blob,dtype={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']],count=a['count']*{'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']],offset=v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(a['count'],-1).astype(float)

 sg=saved if changed else g;readacc=savedacc if changed else acc;primitives=[];textures={}
 for ni,node in enumerate(sg['nodes']):
  if 'mesh'not in node:continue
  for p in sg['meshes'][node['mesh']]['primitives']:primitives.append((ni,p,readacc(p['attributes']['POSITION']).astype(float),readacc(p['indices']).astype(int).reshape(-1,3)))
 for mi,m in enumerate(sg['materials']):
  if not changed:textures[mi]=np.array(Image.open(B/f'phase-appearance-prototype-v3/phase-{phase:02}-observed-front.png'))if mi==0 else ns['textures'][mi]
  else:
   imageref=sg['images'][sg['textures'][m['pbrMetallicRoughness']['baseColorTexture']['index']]['source']];view=sg['bufferViews'][imageref['bufferView']];textures[mi]=np.array(Image.open(io.BytesIO(blob[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']])).convert('RGBA'))
 for ni,p,base,indices in primitives:
  material=p['material'];pose=base.copy()
  if ni==0 and phase:pose+=readacc(p['targets'][phase-1]['POSITION'])
  w=(np.c_[pose,np.ones(len(pose))]@ns['world'][ni if ni in ns['world'] else 0].T)[:,:3];xy=np.c_[w[:,0]-594,w[:,2]*math.sin(angle)-w[:,1]*math.cos(angle)-659];depth=w[:,1]*math.sin(angle)+w[:,2]*math.cos(angle);uv=readacc(p['attributes']['TEXCOORD_'+str(sg['materials'][material]['pbrMetallicRoughness']['baseColorTexture'].get('texCoord',0))]);im=textures[material];height,width=im.shape[:2];texture=sg['materials'][material]['pbrMetallicRoughness']['baseColorTexture']['index'];sampler=sg['samplers'][sg['textures'][texture]['sampler']]
  for ti,tri in enumerate(indices):
   t=np.round(xy[tri]*16)/16;a,b,c=t;ab=b-a;ac=c-a;det=ab[0]*ac[1]-ab[1]*ac[0]
   if abs(det)<1e-12 or(det>=0 and not sg['materials'][material].get('doubleSided',False)):continue
   lo=np.maximum(np.ceil(t.min(0)-.5).astype(int),[0,0]);hi=np.minimum(np.floor(t.max(0)-.5).astype(int),[367,356])
   if np.any(hi<lo):continue
   yy,xx=np.mgrid[lo[1]:hi[1]+1,lo[0]:hi[0]+1];x=xx.ravel();y=yy.ravel();q=np.c_[x+.5,y+.5]-a;u=(q[:,0]*ac[1]-q[:,1]*ac[0])/det;v=(ab[0]*q[:,1]-ab[1]*q[:,0])/det;inside=(u>=-1e-8)&(v>=-1e-8)&(u+v<=1+1e-8);x=x[inside];y=y[inside];u=u[inside];v=v[inside];st=uv[tri[0]]+u[:,None]*(uv[tri[1]]-uv[tri[0]])+v[:,None]*(uv[tri[2]]-uv[tri[0]]);tx=np.floor(st[:,0]*width).astype(int);ty=np.floor(st[:,1]*height).astype(int);tx=np.clip(tx,0,width-1)if sampler.get('wrapS',10497)==33071 else tx%width;ty=np.clip(ty,0,height-1)if sampler.get('wrapT',10497)==33071 else ty%height;sample=im[ty,tx].copy()
   if False:
    em=sg['materials'][material]['emissiveTexture'];et=sg['textures'][em['index']];ev=sg['bufferViews'][sg['images'][et['source']]['bufferView']];ei=np.array(Image.open(io.BytesIO(blob[ev.get('byteOffset',0):ev.get('byteOffset',0)+ev['byteLength']])).convert('RGBA'));eu=readacc(p['attributes']['TEXCOORD_'+str(em.get('texCoord',0))]);est=eu[tri[0]]+u[:,None]*(eu[tri[1]]-eu[tri[0]])+v[:,None]*(eu[tri[2]]-eu[tri[0]]);exy=np.floor(est*[ei.shape[1],ei.shape[0]]).astype(int);es=sg['samplers'][et['sampler']]
    for axis,key in enumerate(['wrapS','wrapT']):exy[:,axis]=np.clip(exy[:,axis],0,[ei.shape[1],ei.shape[0]][axis]-1)if es.get(key,10497)==33071 else exy[:,axis]%[ei.shape[1],ei.shape[0]][axis]
    sample[:,:3]=ei[exy[:,1],exy[:,0],:3]
   d=depth[tri[0]]+u*(depth[tri[1]]-depth[tri[0]])+v*(depth[tri[2]]-depth[tri[0]]);wins=((sample[:,3]>=128)if sg['materials'][material].get('alphaMode')=='MASK'else np.ones(len(x),bool))&(d>z[y,x]);x=x[wins];y=y[wins];image[y,x]=sample[wins];z[y,x]=d[wins];owner[y,x]=material*100000+ti
 return image,z,owner
rows=[]
for phase in range(14):
 old,oz,oo=raster(phase,False);new,nz,no=raster(phase,True);native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));domain=native[:,:,3]>0;rgba=np.any(old!=new,axis=2);depth=(oz!=nz);row={'phase':phase,'outside_rgba_changed':int((~domain&rgba).sum()),'outside_depth_changed':int((~domain&depth).sum()),'native_old_bad':int((domain&np.any(old!=native,axis=2)).sum()),'native_new_bad':int((domain&np.any(new!=native,axis=2)).sum()),'outside_changes':[{'xy':[int(x),int(y)],'before_owner':int(oo[y,x]),'after_owner':int(no[y,x])}for y,x in np.argwhere(~domain&(rgba|depth))]};scope=json.loads((B/'static-background-scope-v3/scope.json').read_text())['rows'][phase];static=np.zeros(domain.shape,bool);static_bad=[]
 for pt in scope['points']:
  x,y=pt['xy'];static[y,x]=True
  if new[y,x].tolist()!=pt['background_rgba']:static_bad.append({'xy':[x,y],'expected':pt['background_rgba'],'actual':new[y,x].tolist()})
 unimplicated=~domain&~static;finite=np.isfinite(oz)&np.isfinite(nz);dd=np.zeros(oz.shape);dd[finite]=np.abs(oz[finite]-nz[finite]);row.update({'static_points':int(static.sum()),'static_source_rgba_mismatches':static_bad,'unimplicated_rgba_changes':int((unimplicated&rgba).sum()),'unimplicated_depth_visibility_changes':int((unimplicated&(np.isfinite(oz)!=np.isfinite(nz))).sum()),'unimplicated_depth_max_absolute_difference':float(dd[unimplicated&finite].max(initial=0)),'unimplicated_depth_over_1e_minus4':int((unimplicated&finite&(dd>1e-4)).sum())});np.savez_compressed(O/f'phase-{phase:02}-depth.npz',before=oz,after=nz);rows.append(row);Image.fromarray(old).save(O/f'phase-{phase:02}-before-cpu.png');Image.fromarray(new).save(O/f'phase-{phase:02}-after-cpu.png');print({k:v for k,v in row.items()if k!='outside_changes'},flush=True)
(O/'report.json').write_text(json.dumps({'status':'CPU_DIAGNOSTIC_NOT_GPU_QUALIFICATION','scope':'Reopened coherent phase model with scoped front edges, rigid backing correction and phase-source/static texture mapping. Independent source1 domain unchanged. Outside changes are reported, not silently exempted.','rows':rows},indent=2)+'\n')

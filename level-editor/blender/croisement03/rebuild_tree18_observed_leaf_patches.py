"""Replace observed curved sheets with small native-source patches, retaining owners and texels."""
import argparse,copy,hashlib,io,json,math,re,struct,time
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('field',type=Path);p.add_argument('output',type=Path);p.add_argument('--cluster-depth-span',type=float,default=0);p.add_argument('--volume-depth',action='store_true');p.add_argument('--tilt-source-planes',action='store_true');p.add_argument('--continuous-cluster-planes',action='store_true');p.add_argument('--wood-depth-map',type=Path);a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=bytearray(raw[28+n:]);oldlen=len(blob);images={};s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=np.array([0,-c,s]);screen_down=np.array([0,-s,-c]);clusters=json.loads(a.field.read_text())['clusters'];centers=np.array([x['center']for x in clusters]);radii=np.array([x['radii']for x in clusters]);records=[];wood_depth=np.load(a.wood_depth_map) if a.wood_depth_map else None
def arr(i):
 ac=d['accessors'][i];bv=d['bufferViews'][ac['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[ac['componentType']]);cols={'VEC3':3,'VEC2':2,'SCALAR':1}[ac['type']];return np.ndarray((ac['count'],cols),dtype=dt,buffer=blob,offset=bv.get('byteOffset',0)+ac.get('byteOffset',0),strides=(bv.get('byteStride',dt.itemsize*cols),dt.itemsize)).copy()
def add(v,kind,ctype):
 blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(v.tobytes());bi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':v.nbytes});ai=len(d['accessors']);acc={'bufferView':bi,'componentType':ctype,'count':len(v),'type':kind}
 if kind=='VEC3':acc.update(min=v.min(0).tolist(),max=v.max(0).tolist())
 d['accessors'].append(acc);return ai
# An opaque gray reverse face is inferred, never an observed-source owner.
backmat=len(d['materials']);d['materials'].append({'name':'Tree18 observed patch UNKNOWN reverse','doubleSided':False,'pbrMetallicRoughness':{'baseColorFactor':[.1274,.1274,.1274,1],'metallicFactor':0,'roughnessFactor':1},'extensions':{'KHR_materials_unlit':{}}})
for nd in d['nodes']:
 name=nd.get('name','')
 if not(name.startswith('Static physical Tree18 static gold lobe')or re.fullmatch(r'tree18-source-phase-\d\d-lobe-\d\d',name)):continue
 mesh=d['meshes'][nd['mesh']];assert len(mesh['primitives'])==1;pr=mesh['primitives'][0];v=arr(pr['attributes']['POSITION']);uv=arr(pr['attributes']['TEXCOORD_0']);tri=arr(pr['indices']).reshape(-1,3);mat=d['materials'][pr['material']];assert 'observed front'in mat['name'];imageidx=d['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]['source']
 if imageidx not in images:
  bv=d['bufferViews'][d['images'][imageidx]['bufferView']];off=bv.get('byteOffset',0);images[imageidx]=np.array(Image.open(io.BytesIO(blob[off:off+bv['byteLength']])).convert('RGBA'))
 im=images[imageidx];h,w=im.shape[:2];xy=np.stack([v[:,0],-s*v[:,1]-c*v[:,2]],1);depth=v@ray;zbuf=np.full((960,1408),-np.inf);uvbuf=np.zeros((960,1408,2),np.float32)
 for face in tri:
  t=xy[face];lo=np.maximum(np.floor(t.min(0)-.5).astype(int),[0,0]);hi=np.minimum(np.ceil(t.max(0)-.5).astype(int),[1407,959])
  if np.any(hi<lo):continue
  xx,yy=np.meshgrid(np.arange(lo[0],hi[0]+1),np.arange(lo[1],hi[1]+1));x,y=xx.ravel(),yy.ravel();q=np.stack([x+.5,y+.5],1)-t[0];u,vv=t[1]-t[0],t[2]-t[0];det=u[0]*vv[1]-u[1]*vv[0]
  if abs(det)<1e-10:continue
  b=(q[:,0]*vv[1]-q[:,1]*vv[0])/det;cc=(u[0]*q[:,1]-u[1]*q[:,0])/det;bary=np.stack([1-b-cc,b,cc],1);tex=bary@uv[face];ix=np.clip(np.floor(tex[:,0]*w).astype(int),0,w-1);iy=np.clip(np.floor(tex[:,1]*h).astype(int),0,h-1);z=bary@depth[face];valid=(bary>=-1e-7).all(1)&(im[iy,ix,3]>=128)&(z>zbuf[y,x]);zbuf[y[valid],x[valid]]=z[valid];uvbuf[y[valid],x[valid]]=tex[valid]
 y,x=np.where(np.isfinite(zbuf));originaldepth=zbuf[y,x];tex=uvbuf[y,x];base=np.stack([x+.5,-s*(y+.5),-c*(y+.5)],1);front=np.full(len(x),-np.inf);back=np.full(len(x),-np.inf);fallback=np.zeros(len(x));closest=np.full(len(x),np.inf)
 for center,rad in zip(centers,radii):
  q=(base-center)/rad;dr=ray/rad;aa=dr@dr;bb=2*(q@dr);cc=(q*q).sum(1)-1;disc=bb*bb-4*aa*cc;hit=disc>=0;candidate=(-bb+np.sqrt(np.maximum(disc,0)))/(2*aa);take=hit&(candidate>front);front[take]=candidate[take];back[take]=(-bb[take]-np.sqrt(disc[take]))/(2*aa);distance=cc-bb*bb/(4*aa);near=distance<closest;fallback[near]=-bb[near]/(2*aa);closest=np.minimum(closest,distance)
 misses=~np.isfinite(front);front[misses]=fallback[misses];back[misses]=front[misses]-36;# A stable source-space Voronoi partition groups adjacent texels into small
 # leaf clusters. The same depth offset is used by every ownership node and
 # animation phase, retaining the original per-ray ordering.
 nearest=np.full(len(x),np.inf);cluster_offset=np.zeros(len(x));cluster_fraction=np.zeros(len(x));cluster_slope=np.zeros((len(x),2));cluster_anchor=np.zeros((len(x),2));gx=x//5;gy=y//5
 for dx in [-1,0,1]:
  for dy in [-1,0,1]:
   cx=gx+dx;cy=gy+dy;seed=(cx.astype(np.int64)*73856093)^(cy.astype(np.int64)*19349663)
   jitterx=((seed*1664525+1013904223)%65536)/65536; jittery=((seed*22695477+1)%65536)/65536
   distance=(x-(cx+jitterx)*5)**2+(y-(cy+jittery)*5)**2;take=distance<nearest
   cluster_anchor[take]=np.stack([(cx[take]+jitterx[take])*5+.5,(cy[take]+jittery[take])*5+.5],1);cluster_fraction[take]=((seed[take]*1103515245+12345)%65536)/65536;cluster_offset[take]=cluster_fraction[take]*a.cluster_depth_span;cluster_slope[take,0]=2.6*(((seed[take]*214013+2531011)%65536)/65536-.5);cluster_slope[take,1]=2.6*(((seed[take]*134775813+1)%65536)/65536-.5);nearest=np.minimum(nearest,distance)
 target=(back+(.25+.70*cluster_fraction)*(front-back)) if a.volume_depth else front+8+cluster_offset
 if wood_depth is not None:target=np.maximum(target,wood_depth[y,x]+2)
 if a.continuous_cluster_planes:
  assert a.tilt_source_planes and a.volume_depth
  # Evaluate one depth at each deterministic cluster seed, then extend its
  # plane across all owned pixels. Tilting each pixel around a different
  # center leaves disconnected slivers instead of a coherent leaf patch.
  anchor_base=np.stack([cluster_anchor[:,0],-s*cluster_anchor[:,1],-c*cluster_anchor[:,1]],1)
  anchor_front=np.full(len(x),-np.inf);anchor_back=np.full(len(x),-np.inf);anchor_nearest=np.full(len(x),np.inf);anchor_fallback=np.zeros(len(x))
  for centroid,rad in zip(centers,radii):
   q=(anchor_base-centroid)/rad;dr=ray/rad;aa=dr@dr;bb=2*(q@dr);cc=(q*q).sum(1)-1;disc=bb*bb-4*aa*cc;hit=disc>=0;candidate=(-bb+np.sqrt(np.maximum(disc,0)))/(2*aa);take=hit&(candidate>anchor_front);anchor_front[take]=candidate[take];anchor_back[take]=(-bb[take]-np.sqrt(disc[take]))/(2*aa);distance=cc-bb*bb/(4*aa);near=distance<anchor_nearest;anchor_fallback[near]=-bb[near]/(2*aa);anchor_nearest=np.minimum(anchor_nearest,distance)
  missed=~np.isfinite(anchor_front);anchor_front[missed]=anchor_fallback[missed];anchor_back[missed]=anchor_front[missed]-36
  anchor_depth=anchor_back+(.25+.70*cluster_fraction)*(anchor_front-anchor_back)
  if wood_depth is not None:
   # A cluster-wide conservative floor preserves a single plane even where
   # only one of its pixels overlaps protected branch or terminal geometry.
   wood_floor=np.full(len(x),-np.inf);ax=np.floor(cluster_anchor[:,0]).astype(int);ay=np.floor(cluster_anchor[:,1]).astype(int)
   for ox in range(-9,10):
    for oy in range(-9,10):
     px=np.clip(ax+ox,0,1407);py=np.clip(ay+oy,0,959);required=wood_depth[py,px]+3-cluster_slope[:,0]*(px+.5-cluster_anchor[:,0])-cluster_slope[:,1]*(py+.5-cluster_anchor[:,1]);wood_floor=np.maximum(wood_floor,required)
   anchor_depth=np.maximum(anchor_depth,wood_floor)
  target=anchor_depth+(cluster_slope*(np.stack([x+.5,y+.5],1)-cluster_anchor)).sum(1)
 target=target+.01*(originaldepth-800);center=base+target[:,None]*ray
 # Four corners span exactly one original camera pixel; original material UV is constant
 # at its verified source sample, so front/back surface folds cannot select another texel.
 corners=np.array([[-.5,-.5],[.5,-.5],[.5,.5],[-.5,.5]]);verts=(center[:,None,:]+corners[None,:,0,None]*np.array([1,0,0])+corners[None,:,1,None]*screen_down+(corners[None,:,:]*cluster_slope[:,None,:]).sum(2)[:,:,None]*ray*int(a.tilt_source_planes)).reshape(-1,3).astype('<f4');texcoords=np.repeat(tex,4,axis=0).astype('<f4');faces=(np.arange(len(x))[:,None,None]*4+np.array([[0,2,1],[0,3,2]])).astype('<u4').reshape(-1)
 frontpr={'attributes':{'POSITION':add(verts,'VEC3',5126),'TEXCOORD_0':add(texcoords,'VEC2',5126)},'indices':add(faces,'SCALAR',5125),'material':pr['material']};mat['doubleSided']=False;reverse=(verts-.02*ray).astype('<f4');reversefaces=(np.arange(len(x))[:,None,None]*4+np.array([[0,1,2],[0,2,3]])).astype('<u4').reshape(-1);backpr={'attributes':{'POSITION':add(reverse,'VEC3',5126)},'indices':add(reversefaces,'SCALAR',5125),'material':backmat};mesh['primitives']=[frontpr,backpr];error=float(np.max(abs((-s*verts[:,1]-c*verts[:,2]).reshape(-1,4)-(y[:,None]+np.array([0,0,1,1])))));assert error<.001;records.append({'node':name,'original_material':pr['material'],'owned_native_pixels':len(x),'ray_misses_in_inferred_ellipsoids':int(misses.sum()),'source_projection_error':error,'depth_change_min':float((target-originaldepth).min()),'depth_change_max':float((target-originaldepth).max())})
 if len(records)%8==0:print('source nodes completed',len(records),flush=True)
d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);out=a.output/'model.glb';out.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob);assert blob[:oldlen]==raw[28+n:];(a.output/'receipt.json').write_text(json.dumps({'status':'PRIVATE_OBSERVED_PATCH_GEOMETRY_REQUIRES_ALL_GUARDS','input_sha256':hashlib.sha256(raw).hexdigest(),'model_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'cluster_depth_span_world':a.cluster_depth_span,'within_volume_depth':a.volume_depth,'tilted_source_planes':a.tilt_source_planes,'continuous_cluster_planes':a.continuous_cluster_planes,'wood_depth_map':str(a.wood_depth_map)if a.wood_depth_map else None,'source_ownership_nodes_preserved':True,'original_images_and_animations_preserved':True,'wood_and_hidden_leaf_volumes_unchanged':True,'observed_source_patches':records,'limits':['Native-facing unit-pixel patches retain exact verified original texels; depth and gray reverse faces are new inference.','Original per-pixel layer ordering retained with0.01scaled depth differences; actual14phaseRGBA must prove this.','Fallback at rays missing ellipsoids is provisional, must review structural support and side silhouette.','No new source roles or approved geometry inferred.']},indent=2)+'\n');print({'model_bytes':out.stat().st_size,'patches':sum(x['owned_native_pixels']for x in records)})

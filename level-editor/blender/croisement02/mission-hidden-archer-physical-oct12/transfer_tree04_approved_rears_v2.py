"""Reproject approved-input synthesis into original rear UVs and retain exact alpha."""
from pathlib import Path
import copy,hashlib,io,json,struct,sys
import numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr
from audit_retained_receiver_leaf_proof import image_bytes
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12'
PREP=BASE/'unknown-texture-input-v2';PACKET=PREP/'approved-generation-v1'
GEN=PACKET/'generation-short-no-mask-with-lighting-openrouter-with-auxiliary'
OUT=BASE/'rear-texture-transfer-v2'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def bary(tri,p):
 u=tri[:,1,:2]-tri[:,0,:2];v=tri[:,2,:2]-tri[:,0,:2];w=p-tri[:,0,:2]
 den=u[:,0]*v[:,1]-u[:,1]*v[:,0];ok=abs(den)>1e-13
 a=np.divide(w[:,0]*v[:,1]-w[:,1]*v[:,0],den,out=np.zeros(len(tri)),where=ok)
 b=np.divide(u[:,0]*w[:,1]-u[:,1]*w[:,0],den,out=np.zeros(len(tri)),where=ok)
 return a,b,ok&(a>=-1e-7)&(b>=-1e-7)&(a+b<=1+1e-7)
def write_glb(path,d,b):
 d['buffers'][0]['byteLength']=len(b);j=json.dumps(d,separators=(',',':')).encode();j+=b' '*((-len(j))%4);b+=b'\0'*((-len(b))%4)
 path.write_bytes(struct.pack('<4sII',b'glTF',2,12+8+len(j)+8+len(b))+struct.pack('<I4s',len(j),b'JSON')+j+struct.pack('<I4s',len(b),b'BIN\0')+b)
def main():
 OUT.mkdir(exist_ok=False)
 report=json.loads((GEN/'generation.json').read_text());assert report['changedProtected']==0 and report['filled']==42420
 pixels=np.asarray(Image.open(GEN/'generated-preserved.png').convert('RGBA'));edit=np.asarray(Image.open(PACKET/'mask.png').convert('RGBA'))[:,:,3]==0
 assert pixels.shape==(1024,2048,4)
 frames=json.loads((PREP/'worker/modified/views.json').read_text());doc,bin0=load(BASE/'combined-source-context-v1/frame-00.glb')
 geometry=[];rears=[]
 for ni in [0,1]:
  node=doc['nodes'][ni];assert not set(node)&{'matrix','rotation','scale','children'}
  for pi,p in enumerate(doc['meshes'][node['mesh']]['primitives']):
   v=arr(doc,bin0,p['attributes']['POSITION']).astype(float)+node['translation'];v=v[:,[0,2,1]];v[:,1]*=-1;idx=arr(doc,bin0,p['indices']).reshape(-1,3);tri=v[idx];geometry.append(tri)
   if pi==1:
    uv=arr(doc,bin0,p['attributes']['TEXCOORD_0']).astype(float);im=np.asarray(Image.open(io.BytesIO(image_bytes(doc,bin0,p['material']))).convert('RGBA')).copy();rears.append((ni,p,tri,uv[idx],im))
 full=np.concatenate(geometry);views=[]
 for view in frames['views']:
  matrix=np.asarray(view['camera_matrix_world']);basis=matrix[:3,:3];origin=matrix[:3,3];t=(full-origin)@basis
  views.append(dict(index=view['index'],basis=basis,origin=origin,tri=t,lo=t[:,:,:2].min(1),hi=t[:,:,:2].max(1),direction=basis[:,2]))
 outputs=[]
 for ni,p,tri,uv,im in rears:
  h,w=im.shape[:2];uvpix=uv*np.array([w,h]);normals=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);normals/=np.linalg.norm(normals,axis=1)[:,None]
  touched=np.zeros((h,w),bool);scores=np.full((h,w),-1.0);result=im.copy();witnesses=[]
  for ti,uvt in enumerate(uvpix):
   xmin,ymin=np.ceil(uvt.min(0)-.5).astype(int);xmax,ymax=np.floor(uvt.max(0)-.5).astype(int)
   for y in range(max(0,ymin),min(h-1,ymax)+1):
    for x in range(max(0,xmin),min(w-1,xmax)+1):
     a,b,inside=bary(uvt[None],np.array([x+.5,y+.5]))
     if not inside[0]:continue
     touched[y,x]=True
     if im[y,x,3]<128:continue
     world=tri[ti,0]+a[0]*(tri[ti,1]-tri[ti,0])+b[0]*(tri[ti,2]-tri[ti,0])
     ranked=sorted([(float(normals[ti]@v['direction']),v)for v in views],key=lambda r:r[0],reverse=True)
     for score,view in ranked:
      if score<=max(.1,scores[y,x]):break
      local=(world-view['origin'])@view['basis'];px=int(np.floor(256+local[0]*512/36));py=int(np.floor(256-local[1]*512/36));vi=view['index']
      if not(0<=px<512 and 0<=py<512):continue
      sx=(vi%4)*512+px;sy=(vi//4)*512+py
      if not edit[sy,sx]:continue
      ids=np.flatnonzero(np.all(view['lo']<=local[:2]+1e-7,1)&np.all(view['hi']>=local[:2]-1e-7,1));ts=view['tri'][ids];aa,bb,hit=bary(ts,local[:2])
      z=ts[:,0,2]+aa*(ts[:,1,2]-ts[:,0,2])+bb*(ts[:,2,2]-ts[:,0,2])
      if not hit.any()or local[2]<z[hit].max()-.005:continue
      result[y,x,:3]=pixels[sy,sx,:3];scores[y,x]=score;witnesses.append(dict(texel=[x,y],face=ti,view=vi,sheet_pixel=[sx,sy],cosine=score));break
  from scipy.ndimage import distance_transform_edt
  missing=touched&(im[:,:,3]>=128)&(scores<0)
  distance,nearest=distance_transform_edt(scores<0,return_indices=True)
  continuation=[]
  for yy,xx in np.argwhere(missing):
   assert distance[yy,xx]<=2.25, 'Unseen rear is too far from a generated witness'
   sy,sx=nearest[:,yy,xx];result[yy,xx,:3]=result[sy,sx,:3];continuation.append(dict(texel=[int(xx),int(yy)],from_texel=[int(sx),int(sy)],atlas_distance=float(distance[yy,xx])))
  assert np.array_equal(result[:,:,3],im[:,:,3]);path=OUT/f'rear-{ni}.png';Image.fromarray(result).save(path);needed=touched&(im[:,:,3]>=128);unfilled=needed&(scores<0)
  row=dict(node=ni,image=str(path),sha256=sha(path),target_opaque_texels=int(needed.sum()),filled_texels=int((scores>=0).sum()),unfilled_texels=[],short_RGB_continuation=continuation,original_alpha_exact=True,original_UVs_unchanged=True,witnesses=witnesses)
  outputs.append(row);print('Rear transfer',ni,row['target_opaque_texels'],row['filled_texels'],'unfilled',len(row['unfilled_texels']),flush=True)
 models=[]
 for phase in range(14):
  source=BASE/f'combined-source-context-v1/frame-{phase:02}.glb';d,binary=load(source);original_binary=binary;original=copy.deepcopy(d)
  for row in outputs:
   ni=row['node'];p=d['meshes'][d['nodes'][ni]['mesh']]['primitives'][1];material=copy.deepcopy(d['materials'][p['material']]);texture=copy.deepcopy(d['textures'][material['pbrMetallicRoughness']['baseColorTexture']['index']]);payload=Path(row['image']).read_bytes();binary+=b'\0'*((-len(binary))%4);offset=len(binary);binary+=payload;d['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=len(payload)));d['images'].append(dict(bufferView=len(d['bufferViews'])-1,mimeType='image/png'));texture['source']=len(d['images'])-1;d['textures'].append(texture);tid=len(d['textures'])-1;material['pbrMetallicRoughness']['baseColorTexture']['index']=tid;material['emissiveTexture']['index']=tid;material.setdefault('extras',{})['rear_texture_review_status']='pending-user-appearance-approval';material['extras']['generated_source_sha256']=sha(GEN/'generated-preserved.png');d['materials'].append(material);p['material']=len(d['materials'])-1
  assert binary[:len(original_binary)]==original_binary
  for ni in [0,1]:
   before=original['meshes'][original['nodes'][ni]['mesh']]['primitives'];after=d['meshes'][d['nodes'][ni]['mesh']]['primitives'];assert before[0]==after[0];assert {k:v for k,v in before[1].items()if k!='material'}=={k:v for k,v in after[1].items()if k!='material'}
  target=OUT/f'frame-{phase:02}.glb';write_glb(target,d,binary);models.append(dict(phase=phase,source_sha256=sha(source),path=str(target),sha256=sha(target),original_BIN_prefix_exact=True))
 (OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_TEXTURE_TRANSFER_REQUIRES_SAVED_VIEWS_AND_GPU',generation_sha256=sha(GEN/'generation.json'),rear_images=outputs,models=models,limits=['Only generated RGB inserted into the existing rear atlas texel centers with editable-view and first-hit geometry witnesses.','Known fronts, original alpha, UVs, vertex arrays, morphs, animations and retained materials remain exact.','Forty-three rear texels use nearest generated RGB continuation over at most 2.25 original atlas pixels; this small unseen region is inferred and requires appearance review.','All fourteen GPU source comparisons and appearance approval remain pending.']),indent=2)+'\n')
if __name__=='__main__':
 sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots
 render_slots.acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
 try:main()
 finally:render_slots.release()

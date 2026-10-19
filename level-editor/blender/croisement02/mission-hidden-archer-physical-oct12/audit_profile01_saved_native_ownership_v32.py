"""Trace source pixel centers through saved triangles and nearest alpha cutouts."""
from pathlib import Path
import sys,json,io,math,hashlib
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_retained_receiver_leaf_proof import load,arr
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
phase=sys.argv[1];model=B/'initial-saved-model-v27/model.glb' if phase=='initial' else B/'remaining-state-geometry-v32'/phase/'saved/model.glb'
frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase)
source=B/f'four-reference-state-inputs-v26/{phase}-known-source.png';rgba=np.array(Image.open(source).convert('RGBA'));h,w=rgba.shape[:2];ox,oy=np.array(frame['top_left'])-1
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));d,z=load(model);depth=np.full((h,w),-np.inf);owner=np.full((h,w),-1);sample=np.zeros_like(rgba);yy,xx=np.mgrid[:h,:w];xy=np.c_[xx.ravel()+ox+.5,yy.ravel()+oy+.5]
assert all(not any(k in node for k in ['translation','rotation','scale','matrix']) for node in d['nodes'])
assert all(sm.get('magFilter')==9728 and sm.get('minFilter')==9728 and sm.get('wrapS')==33071 and sm.get('wrapT')==33071 for sm in d['samplers'])
assert all(not mat.get('doubleSided',False) and mat['alphaMode'] in ['OPAQUE','MASK'] for mat in d['materials'])
for mesh in d['meshes']:
 for prim in mesh['primitives']:
  mid=prim['material'];mat=d['materials'][mid];pbr=mat['pbrMetallicRoughness'];p=arr(d,z,prim['attributes']['POSITION']);q=np.c_[p[:,0],s*p[:,2]-c*p[:,1],c*p[:,2]+s*p[:,1]];uv=arr(d,z,prim['attributes']['TEXCOORD_0']);ids=arr(d,z,prim['indices']) if 'indices' in prim else np.arange(len(q));tris=q[ids.reshape(-1,3)];uvs=uv[ids.reshape(-1,3)];tex=None
  if 'baseColorTexture' in pbr:
   image=d['images'][d['textures'][pbr['baseColorTexture']['index']]['source']];bv=d['bufferViews'][image['bufferView']];a=bv.get('byteOffset',0);tex=np.array(Image.open(io.BytesIO(z[a:a+bv['byteLength']])).convert('RGBA'))
  for tri,tuv in zip(tris,uvs):
   u=tri[1,:2]-tri[0,:2];v=tri[2,:2]-tri[0,:2];det=u[0]*v[1]-u[1]*v[0]
   if det>=-1e-9:continue # Art transform reverses handedness; front winding is negative.
   off=xy-tri[0,:2];a=(off[:,0]*v[1]-off[:,1]*v[0])/det;b=(u[0]*off[:,1]-u[1]*off[:,0])/det;hit=(a>=-1e-7)&(b>=-1e-7)&(a+b<=1+1e-7);ix=np.where(hit)[0]
   if not len(ix):continue
   dep=tri[0,2]+a[ix]*(tri[1,2]-tri[0,2])+b[ix]*(tri[2,2]-tri[0,2]);coords=tuv[0]+a[ix,None]*(tuv[1]-tuv[0])+b[ix,None]*(tuv[2]-tuv[0]);color=np.full((len(ix),4),255,np.uint8)
   if tex is not None:
    tx=np.clip(np.floor(coords[:,0]*tex.shape[1]).astype(int),0,tex.shape[1]-1);ty=np.clip(np.floor(coords[:,1]*tex.shape[0]).astype(int),0,tex.shape[0]-1);color=tex[ty,tx]
   accept=(color[:,3]>=mat.get('alphaCutoff',.5)*255)&(dep>depth.ravel()[ix]+1e-6)
   ix=ix[accept];depth.ravel()[ix]=dep[accept];owner.ravel()[ix]=mid;sample.reshape(-1,4)[ix]=color[accept]
known=np.array([m['name']=='Exact native source projection' for m in d['materials']]);seen=owner>=0;native=rgba[:,:,3]>=128;correct=np.zeros((h,w),bool);correct[seen]=known[owner[seen]];r=dict(model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),phase=phase,source_pixels=int(native.sum()),missing=int((native&~seen).sum()),inferred_over_source=int((native&seen&~correct).sum()),extra_center_hits=int((~native&seen).sum()),source_rgb_mismatch=int((native&correct&np.any(sample[:,:,:3]!=rgba[:,:,:3],axis=2)).sum()),limits=['CPU pixel-center triangle/nearest-MASK policy; does not replace actual runtime GPU inspection or subpixel edge review.'])
r['status']='PASS_SAVED_NATIVE_CENTER_OWNERSHIP' if not any(r[k] for k in ['missing','inferred_over_source','extra_center_hits','source_rgb_mismatch']) else 'HOLD_SAVED_NATIVE_CENTER_OWNERSHIP'
out=model.parent/'native-center-ownership.json';out.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))

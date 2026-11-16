"""Trace actual native-camera differences to atlas texels and restore their guard."""
from pathlib import Path
import sys,json,io,math
import numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];B=WT/'level-editor/work/active/croisement03/recovery-oct12-v1';O=B/'bank052-rear-correction-oct25-v3';sys.path.insert(0,str(B/'mission-families-oct23-v2/tools'));import glbio
P=B/'bank-publication-bank-oct24-v1/stage/3d-assets/croisement03/croisement03-group-052/model.glb';j,b=glbio.load(P);M=glbio.node_matrices(j);S,C=math.sin(math.radians(35)),math.cos(math.radians(35));a=np.array(Image.open(O/'appearance-gallery/native-cpu-before.png'));after=np.array(Image.open(O/'appearance-gallery/native-cpu-after.png'));diff=np.argwhere(np.any(a!=after,axis=2));records=[]
for ry,rx in diff:
 px,py=rx+130+.5,ry+140+.5;best=None
 for ni,n in enumerate(j['nodes']):
  if 'mesh' not in n:continue
  for prim in j['meshes'][n['mesh']]['primitives']:
   pos=glbio.accessor(j,b,prim['attributes']['POSITION'])@M[ni][:3,:3].T+M[ni][:3,3]+[379,0,558];ix=glbio.accessor(j,b,prim['indices']).reshape(-1,3);x=pos[ix,0];y=pos[ix,2]*S-pos[ix,1]*C;den=(y[:,1]-y[:,2])*(x[:,0]-x[:,2])+(x[:,2]-x[:,1])*(y[:,0]-y[:,2]);valid=abs(den)>1e-12;safe=np.where(valid,den,1);w0=((y[:,1]-y[:,2])*(px-x[:,2])+(x[:,2]-x[:,1])*(py-y[:,2]))/safe;w1=((y[:,2]-y[:,0])*(px-x[:,2])+(x[:,0]-x[:,2])*(py-y[:,2]))/safe;w2=1-w0-w1;valid&=(w0>=0)&(w1>=0)&(w2>=0)
   if not valid.any():continue
   weights=np.stack([w0,w1,w2],1);depth=np.sum(weights*(pos[ix]@np.array([0,S,C])),axis=1);depth[~valid]=-np.inf;k=int(np.argmax(depth))
   if best is not None and depth[k]<=best['depth']:continue
   mat=j['materials'][prim['material']];ref=mat['pbrMetallicRoughness']['baseColorTexture'];uv=glbio.accessor(j,b,prim['attributes'][f"TEXCOORD_{ref.get('texCoord',0)}"]);u=weights[k]@uv[ix[k]];im=j['images'][j['textures'][ref['index']]['source']];rgba=np.array(Image.open(io.BytesIO(glbio.view_bytes(j,b,im['bufferView']))).convert('RGBA'));h,w=rgba.shape[:2];tx,ty=np.clip(np.floor(u*[w,h]).astype(int),[0,0],[w-1,h-1]);best={'native_xy':[int(px-.5),int(py-.5)],'depth':float(depth[k]),'material':mat['name'],'atlas_xy':[int(tx),int(ty)],'old_rgba':rgba[ty,tx].tolist()}
 assert best and best['material'].startswith('Inferred bank');records.append(best)
old=np.array(Image.open(B/'bank-visual-owner-audit-oct25-v1/group052-image0.png').convert('RGBA'));new=np.array(Image.open(O/'candidate/inferred-stone.png').convert('RGBA'));guard=np.zeros(old.shape[:2],bool)
for rec in records:
 x,y=rec['atlas_xy'];guard[max(0,y-3):y+4,max(0,x-3):x+4]=True
new[guard]=old[guard];D=O/'candidate-v2';D.mkdir(exist_ok=False);Image.fromarray(new).save(D/'inferred-stone.png');Image.fromarray((guard*255).astype('uint8')).save(D/'additional-native-guard.png');(D/'guard-trace.json').write_text(json.dumps({'status':'RESTORE_NATIVE_CAMERA_MISSED_TEXELS','native_pixels':records,'guard_texels':int(guard.sum()),'changed_atlas_texels_restored':int(np.any(np.array(Image.open(O/'candidate/inferred-stone.png').convert('RGBA'))[guard]!=old[guard],axis=1).sum()),'source':'Exact installed inferred image bytes; no invented content or generation.'},indent=2)+'\n');print(records)

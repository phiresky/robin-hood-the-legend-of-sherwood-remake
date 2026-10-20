"""Measure occupied leaf surface samples rather than transparent card bounds."""
import argparse,hashlib,io,json,re,struct
from pathlib import Path
import numpy as np
from PIL import Image
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);a=p.parse_args();raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=raw[28+n:];images={};points=[]
def arr(i):
 ac=d['accessors'][i];v=d['bufferViews'][ac['bufferView']];dt=np.dtype({5126:'<f4',5125:'<u4',5123:'<u2'}[ac['componentType']]);cols={'VEC3':3,'VEC2':2,'SCALAR':1}[ac['type']];return np.ndarray((ac['count'],cols),dtype=dt,buffer=blob,offset=v.get('byteOffset',0)+ac.get('byteOffset',0),strides=(v.get('byteStride',dt.itemsize*cols),dt.itemsize)).copy()
def walk(i,parent):
 nd=d['nodes'][i];name=nd.get('name','');phase=re.fullmatch(r'tree18-source-phase-(\d\d)',name)
 if phase and int(phase[1])!=0:return
 m=np.eye(4)
 if 'matrix'in nd:m=np.array(nd['matrix']).reshape(4,4).T
 else:
  x,y,z,w=nd.get('rotation',[0,0,0,1]);m[:3,:3]=np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])@np.diag([1,1,1]if phase else nd.get('scale',[1,1,1]));m[:3,3]=nd.get('translation',[0,0,0])
 m=parent@m
 if 'mesh'in nd:
  for pr in d['meshes'][nd['mesh']]['primitives']:
   mat=d['materials'][pr['material']];name=mat.get('name','')
   if not('observed front'in name or name in ['Tree18 local leaf clusters UNKNOWN','EXPLICIT_UNKNOWN_LEAF_INTERIOR']):continue
   v=arr(pr['attributes']['POSITION'])@m[:3,:3].T+m[:3,3];tri=arr(pr['indices']).reshape(-1,3);uv=arr(pr['attributes']['TEXCOORD_0']);tex=mat['pbrMetallicRoughness']['baseColorTexture']['index'];ii=d['textures'][tex]['source']
   if ii not in images:
    bv=d['bufferViews'][d['images'][ii]['bufferView']];off=bv.get('byteOffset',0);images[ii]=np.array(Image.open(io.BytesIO(blob[off:off+bv['byteLength']])).convert('RGBA'))
   im=images[ii];h,w=im.shape[:2]
   for bary in [[1/3]*3,[.8,.1,.1],[.1,.8,.1],[.1,.1,.8]]:
    q=np.einsum('ntc,t->nc',v[tri],bary);t=np.einsum('ntc,t->nc',uv[tri],bary);ix=np.clip((t[:,0]*w).astype(int),0,w-1);iy=np.clip((t[:,1]*h).astype(int),0,h-1);points.append(q[im[iy,ix,3]>=128])
 for child in nd.get('children',[]):walk(child,m)
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
v=np.concatenate(points);cells=np.unique(np.floor(v[:,[0,2]]).astype(int),axis=0);lo=v.min(0);hi=v.max(0);q=np.percentile(cells,[5,95],axis=0);report={'model_sha256':hashlib.sha256(raw).hexdigest(),'sample_count':len(v),'opaque_top_cells':len(cells),'width':float(hi[0]-lo[0]),'depth':float(hi[2]-lo[2]),'depth_over_width':float((hi[2]-lo[2])/(hi[0]-lo[0])),'central90_width_depth':(q[1]-q[0]).tolist(),'limits':['Phase00 opaque triangle samples, four per triangle; extrema approximate.','Top cells are unweighted by projected side opacity; no density or full occupancy proof.']};a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

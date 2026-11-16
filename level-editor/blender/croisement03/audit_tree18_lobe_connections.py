"""Check saved continuous lobe volumes and their branch-to-rear overlap chain."""
import argparse,hashlib,json,struct
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('candidate',type=Path);a=p.parse_args();model=a.candidate/'model.glb';r=model.read_bytes();n=struct.unpack_from('<I',r,12)[0];d=json.loads(r[20:20+n]);blob=r[28+n:];receipt=json.loads((a.candidate/'receipt.json').read_text());node=next(x for x in d['nodes']if x.get('name')=='coherent-inferred-interior-UNKNOWN');prim=d['meshes'][node['mesh']]['primitives'][0]
def arr(index,k,dtype):
 ac=d['accessors'][index];v=d['bufferViews'][ac['bufferView']];return np.ndarray((ac['count'],k),dtype=dtype,buffer=blob,offset=v.get('byteOffset',0)+ac.get('byteOffset',0),strides=(v.get('byteStride',np.dtype(dtype).itemsize*k),np.dtype(dtype).itemsize)).copy()
v=arr(prim['attributes']['POSITION'],3,'<f4');inds=arr(prim['indices'],1,'<u4').reshape(-1,3);tris=v[inds];rows=[]
def winding(point,faces):
 vectors=faces-point;aa,bb,cc=vectors[:,0],vectors[:,1],vectors[:,2];na,nb,nc=[np.linalg.norm(x,axis=1)for x in [aa,bb,cc]];num=np.einsum('ij,ij->i',aa,np.cross(bb,cc));den=na*nb*nc+np.einsum('ij,ij->i',aa,bb)*nc+np.einsum('ij,ij->i',bb,cc)*na+np.einsum('ij,ij->i',cc,aa)*nb;return float(np.sum(2*np.arctan2(num,den))/(4*np.pi))
def world(native):
 x,y,z=native;return np.array([x-437,z,-y-869])
clusters=receipt['clusters'];assert len(clusters)==24 and len(tris)==24*624+8*8
for i,c in enumerate(clusters):
 faces=tris[i*624:(i+1)*624];center=world(c['center']);w=winding(center,faces);row={'support':c['support'],'stage':c['stage'],'own_center_winding':w}
 if c['stage']:
  previous=clusters[i-1];point=(center+world(previous['center']))/2;both=[winding(point,tris[j*624:(j+1)*624])for j in [i-1,i]];row['overlap_midpoint']=point.tolist();row['overlap_winding']=both
 else:row['branch_support_center_inside']=abs(w)>.99
 rows.append(row)
passed=all(abs(x['own_center_winding'])>.99 and all(abs(y)>.99 for y in x.get('overlap_winding',[])) for x in rows)
report={'status':'PASS_CONNECTED_LOBE_VOLUMES' if passed else 'HOLD_LOBE_VOLUME_CONNECTIONS','model_sha256':hashlib.sha256(r).hexdigest(),'rows':rows,'bounds_glTF':{'min':v.min(0).tolist(),'max':v.max(0).tolist(),'width':float(np.ptp(v[:,0])),'depth':float(np.ptp(v[:,2]))},'limits':['This checks geometric volume connectivity; alpha-cut leaf surface contacts remain separate.','Known fronts and eight retained support terminal masses are not changed.']};(a.candidate/'lobe-connections.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status']);print(report['bounds_glTF'])

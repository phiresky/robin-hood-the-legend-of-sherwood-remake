"""Verify saved canopy UVs lie on the exact original atlas triangles."""
import hashlib,json,struct
import numpy as np
from cart_motion_glb_survey import OUT,LIB

def read_glb(path):
 raw=path.read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);data=raw[28+n:]
 def read(i):
  a=doc['accessors'][i];v=doc['bufferViews'][a['bufferView']];width={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']];dtype={5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']];item=np.dtype(dtype).itemsize;return np.ndarray((a['count'],width),dtype=dtype,buffer=data,offset=v.get('byteOffset',0)+a.get('byteOffset',0),strides=(v.get('byteStride',width*item),item)).copy()
 node=next(x for x in doc['nodes']if x.get('name')=='Tipped barrel canopy shell');prim=doc['meshes'][node['mesh']]['primitives'][0];return raw,doc,data,prim,read

def main():
 dest=OUT/'south-cart/canopy-recess-candidate-v7';m=json.loads((dest/'manifest.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];old,od,ob,op,oread=read_glb(LIB/binding['model']);new,nd,nb,np_,nread=read_glb(dest/'candidate.glb');assert hashlib.sha256(old).hexdigest()==binding['model_sha256'];assert hashlib.sha256(new).hexdigest()==m['model_sha256'];assert nb[:len(ob)]==ob
 parents=np.load(dest/'original-parent-face.npy');prewarp=np.load(dest/'prewarp-vertices.npy');oldpos=oread(op['attributes']['POSITION']).astype(float);oldfaces=oread(op['indices']).reshape(-1,3);newfaces=nread(np_['indices']).reshape(-1,3);assert np.array_equal(newfaces,np.arange(len(prewarp)).reshape(-1,3));tri=oldpos[oldfaces[parents]];p=prewarp.reshape(-1,3,3);a=tri[:,0];e1=tri[:,1]-a;e2=tri[:,2]-a;q=p-a[:,None,:];d11=np.einsum('ij,ij->i',e1,e1);d12=np.einsum('ij,ij->i',e1,e2);d22=np.einsum('ij,ij->i',e2,e2);q1=np.einsum('nki,ni->nk',q,e1);q2=np.einsum('nki,ni->nk',q,e2);denom=d11*d22-d12*d12;u=(q1*d22[:,None]-q2*d12[:,None])/denom[:,None];v=(q2*d11[:,None]-q1*d12[:,None])/denom[:,None];weights=np.stack([1-u-v,u,v],axis=2);reconstructed=np.einsum('nki,nij->nkj',weights,tri);plane_error=float(np.abs(reconstructed-p).max());assert plane_error<1e-6;assert weights.min()>-1e-7 and weights.max()<1+1e-7
 errors={}
 for name in ['TEXCOORD_0','TEXCOORD_1']:
  uv=oread(op['attributes'][name])[oldfaces[parents]].astype(float);expected=np.einsum('nki,nij->nkj',weights,uv);actual=nread(np_['attributes'][name]).reshape(expected.shape);errors[name]=float(np.abs(expected-actual).max());assert errors[name]<1e-6
 model_pos=nread(np_['attributes']['POSITION']).astype(float);from cart_panel_source_occlusion import BASIS
 screen_error=float(np.abs((model_pos-prewarp)@BASIS[:2].T).max());assert screen_error<.0002
 report=dict(status='PASS original canopy atlas correspondence',model_sha256=m['model_sha256'],triangles=len(parents),original_binary_preserved=True,maximum_parent_plane_error=plane_error,minimum_barycentric=float(weights.min()),maximum_uv_error=errors,maximum_screen_drift=screen_error,limits=['This verifies interpolation and camera projection, not source ownership of newly exposed pixels or final appearance.']);(dest/'uv-correspondence-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
if __name__=='__main__':main()

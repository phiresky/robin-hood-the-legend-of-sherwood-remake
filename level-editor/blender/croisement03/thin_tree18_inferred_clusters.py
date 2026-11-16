"""Open gaps between inferred foliage clusters without changing native fronts."""
import argparse, hashlib, json, struct, math
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('model',type=Path);p.add_argument('output',type=Path);p.add_argument('--scale',type=float,default=.55);a=p.parse_args()
assert 0<a.scale<1
raw=a.model.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);blob=bytearray(raw[28+n:]);oldlen=len(blob)
node=next(x for x in d['nodes'] if x.get('name')=='coherent-inferred-interior-UNKNOWN');prim=d['meshes'][node['mesh']]['primitives'][0];acc=d['accessors'][prim['attributes']['POSITION']];bv=d['bufferViews'][acc['bufferView']]
assert acc['componentType']==5126 and acc['type']=='VEC3' and acc['count']%6==0
v=np.ndarray((acc['count'],3),dtype='<f4',buffer=blob,offset=bv.get('byteOffset',0)+acc.get('byteOffset',0),strides=(bv.get('byteStride',12),4)).copy();cells=v.reshape(-1,6,3);out=cells.copy();center=cells[:-8].mean(1,keepdims=True);out[:-8]=center+(cells[:-8]-center)*a.scale
assert np.array_equal(out[-8:],cells[-8:])
vv=out.reshape(-1,3).astype('<f4');blob.extend(b'\0'*(-len(blob)%4));off=len(blob);blob.extend(vv.tobytes());vi=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':off,'byteLength':vv.nbytes});ai=len(d['accessors']);d['accessors'].append({'bufferView':vi,'componentType':5126,'count':len(vv),'type':'VEC3','min':vv.min(0).tolist(),'max':vv.max(0).tolist()});prim['attributes']['POSITION']=ai
# Unknown foliage alone is reprojected onto its existing ownership alpha. Shrinking
# positions while retaining its old UVs would move alpha outside that domain.
sine,cosine=math.sin(math.radians(35)),math.cos(math.radians(35))
u=np.stack(((vv[:,0]+437)/1408,(sine*(vv[:,2]+869)-cosine*vv[:,1])/960),1).astype('<f4')
# Preserve the retained terminal UVs exactly as well as their contact geometry.
ua=d['accessors'][prim['attributes']['TEXCOORD_0']];ub=d['bufferViews'][ua['bufferView']]
old_uv=np.ndarray((ua['count'],2),dtype='<f4',buffer=blob,offset=ub.get('byteOffset',0)+ua.get('byteOffset',0),strides=(ub.get('byteStride',8),4)).copy();u[-48:]=old_uv[-48:]
blob.extend(b'\0'*(-len(blob)%4));uo=len(blob);blob.extend(u.tobytes());uvb=len(d['bufferViews']);d['bufferViews'].append({'buffer':0,'byteOffset':uo,'byteLength':u.nbytes});uvi=len(d['accessors']);d['accessors'].append({'bufferView':uvb,'componentType':5126,'count':len(u),'type':'VEC2'});prim['attributes']['TEXCOORD_0']=uvi;d['buffers'][0]['byteLength']=len(blob);enc=json.dumps(d,separators=(',',':')).encode();enc+=b' '*(-len(enc)%4);blob.extend(b'\0'*(-len(blob)%4));a.output.mkdir(parents=True,exist_ok=False);target=a.output/'model.glb';target.write_bytes(struct.pack('<III',0x46546c67,2,28+len(enc)+len(blob))+struct.pack('<II',len(enc),0x4e4f534a)+enc+struct.pack('<II',len(blob),0x004e4942)+blob)
assert blob[:oldlen]==raw[28+n:]
report={'status':'PRIVATE_GAP_DIAGNOSTIC_NOT_APPROVED','input_sha256':hashlib.sha256(raw).hexdigest(),'model_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'scale':a.scale,'changed_clusters':len(cells)-8,'support_contact_clusters_byte_identical':8,'source_accessors_materials_images_uv_animations_unchanged':True,'inferred_uv_reprojected_to_existing_ownership_alpha':True,'interior_bounds_glTF':{'min':vv.min(0).tolist(),'max':vv.max(0).tolist()},'rationale':'Permitted Leicester references show separable foliage layers and branch gaps. Reduce overlap of existing inferred compact masses; preserve source surfaces and eight supported terminals.','limits':['This is a diagnostic of density, not an accepted final crown.','Exact native first-hit audit, depth/width and saved oblique views still required.']};(a.output/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

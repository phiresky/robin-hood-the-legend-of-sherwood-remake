"""Export and independently read back a corrected transition-frame geometry."""
from pathlib import Path
import argparse,json,struct,copy,hashlib,sys,ast
import numpy as np
from scipy.spatial import ConvexHull,cKDTree
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';B=D.parent/'physical-trap-motion-oct13-v1';T=D/'root-endpoint-input-oct20-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--candidate',required=True);args=p.parse_args();O=D/args.candidate;fit=json.loads((O/'fit.json').read_text());scope=fit.get('pose_scope','transition-frame0');old=json.loads((T/'source-fit-v1/fit.json').read_text())['poses'];raw=(T/'source-fit-v1/initial-candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()=='c564857b0302fdd46ca889cb000a61997cfbdf737b6a691976ab35a756a907c9';n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);payload=raw[28+n:];out=copy.deepcopy(doc)
for i,q in enumerate(fit['poses']):
 delta=np.array(q['rotation'])@np.array(old[i]['rotation']).T;node=out['nodes'][i];node['translation']=(delta@(np.array(node.get('translation',[0,0,0]))-old[i]['center'])+q['center']).tolist();node['rotation']=Rotation.from_matrix(delta@Rotation.from_quat(node.get('rotation',[0,0,0,1])).as_matrix()).as_quat().tolist();node.setdefault('extras',{}).update(state_endpoint=scope,native_source_tick=0 if scope=='transition-frame0' else None,geometry_status='private corrected endcap candidate; not approved',appearance_scope='retained terminal diagnostic material; initial source projection not performed')
out.setdefault('extras',{}).update(refinement_status='PRIVATE_GEOMETRY_ONLY',pose_scope=scope,static_ready_state='REPRESENTED; requires review' if scope=='static-ready' else 'NOT REPRESENTED; requires separate source fit')
j=json.dumps(out,separators=(',',':')).encode();j+=b' '*((-len(j))%4);saved=struct.pack('<III',0x46546c67,2,28+len(j)+len(payload))+struct.pack('<II',len(j),0x4e4f534a)+j+struct.pack('<II',len(payload),0x004e4942)+payload;path=O/f'{scope}-candidate.glb';assert not path.exists();path.write_bytes(saved)
# Decode the saved accessors and node transforms, not the fitting vertex arrays.
read=path.read_bytes();n=struct.unpack_from('<I',read,12)[0];check=json.loads(read[20:20+n]);binary=read[28+n:];assert binary==payload
sizes={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4};types={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}
def accessor(index):
 a=check['accessors'][index];v=check['bufferViews'][a['bufferView']];dt=np.dtype(types[a['componentType']]);columns=sizes[a['type']];offset=v.get('byteOffset',0)+a.get('byteOffset',0);stride=v.get('byteStride',dt.itemsize*columns);return np.ndarray((a['count'],columns),dtype=dt,buffer=binary,offset=offset,strides=(stride,dt.itemsize)).copy()
base=json.loads((B/'baseline/log-applied-geometry.json').read_text())['bodies'];world=[];triangles=[];errors=[]
for i,q in enumerate(fit['poses']):
 node=check['nodes'][i];primitive=check['meshes'][node['mesh']]['primitives'];assert len(primitive)==1;primitive=primitive[0];v=accessor(primitive['attributes']['POSITION'])@Rotation.from_quat(node['rotation']).as_matrix().T+node['translation'];faces=accessor(primitive['indices']).reshape(-1,3).astype(int);world.append(v);triangles.append(faces);expected=(np.array(base[i]['vertices'])-base[i]['center'])@np.array(q['rotation']).T+q['center'];errors.append(float(max(cKDTree(v).query(expected)[0].max(),cKDTree(expected).query(v)[0].max())))
assert max(errors)<.001,errors
sys.path.insert(0,str(ROOT/'level-editor/refinement'));sys.path.insert(0,str(B));import render_slots
from terrain_triangle_clearance import Terrain
helper=Path(__file__).with_name('validate_log_depth_tilt_contacts.py');tree=ast.parse(helper.read_text());exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ('unique','shape','gap')],type_ignores=[]),str(helper),'exec'))
render_slots.acquire(directory=args.shared_pool)
try:
 terrain=Terrain(json.loads((B/'baseline/bank-contact-all-triangles.json').read_text())['triangles']);bank=[float(terrain.clearance(v,faces))for v,faces in zip(world,triangles)];shapes=[shape(v)for v in world];pairs=[{'pair':[j,i],'gap':float(gap(shapes[j],shapes[i]))}for i in range(10)for j in range(i)];report={'status':'SAVED_CONTACT_PASS_REQUIRES_VISUAL_REVIEW'if min(bank)>=-1e-4 and min(q['gap']for q in pairs)>=-1e-4 else'SAVED_CONTACT_HOLD','pose_scope':scope,'model_file':path.name,'model_sha256':hashlib.sha256(read).hexdigest(),'source_fit_sha256':hashlib.sha256((O/'fit.json').read_bytes()).hexdigest(),'body_geometry_material_payload_preserved':True,'maximum_vertex_readback_error':max(errors),'bank_clearance':bank,'pair_clearance':pairs,'poses':fit['poses'],'limits':[f'Geometry candidate for {scope} only; other poses are not represented.','Terminal material is diagnostic; source projection and appearance review remain outstanding.','No motion or geometry approval inferred.']};(O/'saved-contact-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in('poses','pair_clearance')}))
finally:render_slots.release()

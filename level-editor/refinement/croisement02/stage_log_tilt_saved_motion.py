"""Reconstruct a private, explicitly unqualified GLB clip from retained log bodies.

The frozen endpoint models remain intact. Animation changes only node transforms;
mesh/material/image payload bytes are retained. This sampled clip does not claim
native stage-clock parity or replace the still-pending endpoint review.
"""
from pathlib import Path
import json,struct,copy,hashlib
import numpy as np
from scipy.spatial.transform import Rotation
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';T=D/'root-endpoint-input-oct20-v1';O=D/'depth-tilt-saved-motion-v1';O.mkdir(exist_ok=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(p):
 raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);return doc,raw[28+n:]
initial_path=T/'source-fit-v1/initial-candidate.glb';terminal_path=T/'terminal-rigid-contact-v8/terminal-candidate.glb'
assert sha(initial_path)=='c564857b0302fdd46ca889cb000a61997cfbdf737b6a691976ab35a756a907c9'
assert sha(terminal_path)=='ddb14d86beed277510497189bf311ffa2f4db1df06ff40d02a66f7b00a1ef4b6'
initial,first_binary=load(initial_path);terminal,original_binary=load(terminal_path)
assert first_binary==original_binary
for key in ('meshes','materials','images','textures','accessors','bufferViews','scenes'):
 assert initial.get(key)==terminal.get(key),key
assert initial['nodes'][10]==terminal['nodes'][10]
source=D/'depth-tilt-support-validation-v1/motion.json';motion=json.loads(source.read_text());assert [r['tick']for r in motion['samples']]==list(range(0,88,3))
end=json.loads((T/'terminal-rigid-contact-v8/export.json').read_text())['poses'];start=json.loads((T/'source-fit-v1/fit.json').read_text())['poses']
for sample,endpoint in [(motion['samples'][0],start),(motion['samples'][-1],end)]:
 for a,b in zip(sample['poses'],endpoint):
  assert np.allclose(a['center'],b['center'],atol=1e-10,rtol=0)
  assert np.allclose(a['rotation'],b['rotation'],atol=1e-10,rtol=0)
doc=copy.deepcopy(initial);payload=bytearray(original_binary);doc.setdefault('bufferViews',[]);doc.setdefault('accessors',[])
def add(values,kind):
 values=np.asarray(values,dtype='<f4');offset=len(payload);payload.extend(values.tobytes());view=len(doc['bufferViews']);doc['bufferViews'].append({'buffer':0,'byteOffset':offset,'byteLength':values.nbytes});accessor=len(doc['accessors']);row={'bufferView':view,'componentType':5126,'count':len(values),'type':kind}
 if kind=='SCALAR':row.update(min=[float(values.min())],max=[float(values.max())])
 doc['accessors'].append(row);return accessor
clock=add([row['tick']/25 for row in motion['samples']],'SCALAR');animation={'name':'Private log-motion support hypothesis, NOT QUALIFIED','channels':[],'samplers':[]};roundoff=[]
for i in range(10):
 t0=np.array(terminal['nodes'][i].get('translation',[0,0,0]));r0=Rotation.from_quat(terminal['nodes'][i].get('rotation',[0,0,0,1])).as_matrix();poses=[];quats=[]
 for frame in motion['samples']:
  pose=frame['poses'][i];r=np.array(pose['rotation'])@np.array(end[i]['rotation']).T;t=r@(t0-np.array(end[i]['center']))+pose['center'];q=Rotation.from_matrix(r@r0).as_quat()
  if frame['tick']in (0,87):
   endpoint=initial if frame['tick']==0 else terminal;t=np.array(endpoint['nodes'][i].get('translation',[0,0,0]));q=np.array(endpoint['nodes'][i].get('rotation',[0,0,0,1]))
  if quats and np.dot(quats[-1],q)<0:q=-q
  poses.append(t);quats.append(q)
 for path,values,kind in [('translation',poses,'VEC3'),('rotation',quats,'VEC4')]:
  accessor=add(values,kind);sampler=len(animation['samplers']);animation['samplers'].append({'input':clock,'output':accessor,'interpolation':'LINEAR'});animation['channels'].append({'sampler':sampler,'target':{'node':i,'path':path}})
 # Reconstruct retained endpoint centers from quantized animation node transforms.
 for k,endpoint in [(0,start),(-1,end)]:
  t=np.array(poses[k],dtype=np.float32).astype(float);r=Rotation.from_quat(np.array(quats[k],dtype=np.float32)).as_matrix();local_center=r0.T@(np.array(end[i]['center'])-t0);actual=r@local_center+t;roundoff.append(float(np.max(abs(actual-endpoint[i]['center']))))
doc['animations']=[animation];doc['buffers'][0]['byteLength']=len(payload);doc.setdefault('extras',{})['refinement_status']='PRIVATE_UNQUALIFIED_MOTION_HYPOTHESIS';doc['extras']['native_stage_clock_status']='UNBOUND; uniform sampled diagnostic clip only'
encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);payload+=b'\0'*((-len(payload))%4);raw=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(payload))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(payload),0x004e4942)+payload
p=O/'private-log-motion.glb';p.write_bytes(raw);saved,binary=load(p);assert binary[:len(original_binary)]==original_binary;assert saved['nodes']==initial['nodes'];assert max(roundoff)<1e-3
report={'status':'PRIVATE_SAVED_GLB_NOT_QUALIFIED','model_sha256':sha(p),'motion_sha256':sha(source),'initial_sha256':sha(initial_path),'terminal_sha256':sha(terminal_path),'mesh_material_image_payload_unchanged':True,'initial_node_defaults_identical':True,'keyframes':len(motion['samples']),'channels':len(animation['channels']),'maximum_endpoint_center_float32_error':max(roundoff),'limitations':['Pending endpoint geometry decision remains pending; no appearance or motion approval.','Two support corrections only; inherited collisions and source mismatches remain.','Native element clocks and frame ownership are not bound.','Requires independent saved-GLB vertex readback, Blender reopen, source/contact views and full motion qualification.']};(O/'reconstruction.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

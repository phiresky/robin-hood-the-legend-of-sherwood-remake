"""Package only the source-qualified late rigid panel interval as a private clip."""
import hashlib,json,struct
import numpy as np
from scipy.spatial.transform import Rotation
from cart_motion_glb_survey import OUT,LIB

def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
 folder=OUT/'south-cart/window-panel-motion-v1';fit_path=folder/'fit.json';fit=json.loads(fit_path.read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];raw=(LIB/binding['model']).read_bytes();assert sha(raw)==fit['model_sha256'];size=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+size]);binary=bytearray(raw[28+size:]);old_length=doc['buffers'][0]['byteLength'];assert not doc.get('animations');parts=fit['parts'];selected=[i for i,n in enumerate(doc['nodes'])if n.get('name')in parts];assert len(selected)==4
 pivot=np.array(fit['pivot']);basis=np.array(fit['projection_basis']);root=doc['scenes'][0]['nodes'][0];assert set(selected)<=set(doc['nodes'][root]['children']);rig=len(doc['nodes']);clip='Private rigid window panel late settling';doc['nodes'].append(dict(name=clip,children=selected,translation=pivot.tolist()));doc['nodes'][root]['children']=[rig]
 for index in selected:
  assert not any(k in doc['nodes'][index]for k in ('matrix','translation','rotation','scale'));doc['nodes'][index]['translation']=(-pivot).tolist()
 trace_path=OUT/'inputs/native/Emb05_FoB_MP/trace.jsonl';trace=trace_path.read_bytes();ticks={}
 for line in trace.splitlines():
  event=json.loads(line);owner=next(o for o in event['owners']if o['source_index']==31)['sprite']
  if owner['active']and owner['row']==1:ticks.setdefault(owner['frame'],event['tick'])
 accepted=sorted([r for r in fit['samples']if r['accepted']],key=lambda r:r['native_frame']);accepted.append(dict(native_frame=99,view_rotation_vector=[0,0,0],screen_translation=[0,0],ncc=1));start=accepted[0]['native_frame'];assert [r['native_frame']for r in accepted]==list(range(start,100));keys=[]
 for row in accepted:
  rotation=basis.T@Rotation.from_rotvec(row['view_rotation_vector']).as_matrix()@basis;translation=pivot+basis.T@np.r_[row['screen_translation'],0];keys.append(dict(native_frame=row['native_frame'],simulation_tick=ticks[row['native_frame']],local_tick=ticks[row['native_frame']]-ticks[start],translation=translation.tolist(),rotation=Rotation.from_matrix(rotation).as_quat().tolist(),ncc=row['ncc']))
 def accessor(values,kind):
  while len(binary)%4:binary.append(0)
  data=np.array(values,dtype='<f4');offset=len(binary);binary.extend(data.tobytes());view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=offset,byteLength=data.nbytes));index=len(doc['accessors']);item=dict(bufferView=view,componentType=5126,count=len(values),type=kind)
  if kind=='SCALAR':item.update(min=[float(data.min())],max=[float(data.max())])
  doc['accessors'].append(item);return index
 times=accessor([[k['local_tick']/25]for k in keys],'SCALAR');translation=accessor([k['translation']for k in keys],'VEC3');quaternions=accessor([k['rotation']for k in keys],'VEC4');doc['animations']=[dict(name=clip,samplers=[dict(input=times,output=translation,interpolation='LINEAR'),dict(input=times,output=quaternions,interpolation='LINEAR')],channels=[dict(sampler=0,target=dict(node=rig,path='translation')),dict(sampler=1,target=dict(node=rig,path='rotation'))])];doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4);binary+=b'\0'*((-len(binary))%4);result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary;assert binary[:old_length]==raw[28+size:28+size+old_length];(folder/'candidate.glb').write_bytes(result)
 manifest=dict(status='PRIVATE WINDOW PANEL ONLY; source-qualified late interval, not whole cart motion',model_sha256=sha(result),source_model_sha256=fit['model_sha256'],fit_sha256=sha(fit_path.read_bytes()),trace_sha256=sha(trace),clip=clip,position=binding['position'],parts=parts,keys=keys,source_mesh_texture_bytes_unchanged=True,pivot=pivot.tolist(),limits=fit['limits']+['Only native frames77–99 are currently accepted; the absent early interval must not be extrapolated.','Endpoint RGB remains fixed in this geometry-only prototype; no phase appearance claim.','Other cart components are deliberately outside this isolated panel scene.']);(folder/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(manifest['model_sha256'],start,keys[-1]['local_tick'])
if __name__=='__main__':main()

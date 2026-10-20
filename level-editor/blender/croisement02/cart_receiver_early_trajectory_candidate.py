"""Join a wheel-constrained early pose to retained later keys without changing geometry."""
import hashlib,json,struct
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation,Slerp
from cart_motion_glb_survey import OUT,LIB,load,SIN,COS

def main():
 root=OUT/'south-cart';source=root/'receiver-subframe-support-v3';m=json.loads((source/'manifest.json').read_text());fit=json.loads((root/'receiver-early-full-pose-fit-v1/report.json').read_text());scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];assert fit['baseline_sha256']==m['source_model_sha256'];objects={n:(v,f)for n,v,f in load(scope['family']['physical']['applied'][0])};vertices=np.unique(np.concatenate([objects[n][0]for n in m['parts']]),axis=0);vertices=vertices[ConvexHull(vertices).vertices]-m['pivot'];keys=[dict(k)for k in m['keys']];end=next(k for k in keys if k['native_frame']==73);slerp=Slerp([64,73],Rotation.from_quat([fit['rotation'],end['rotation']]));first_screen=np.array(fit['fit_parameters'][-2:]);last_screen=np.array(end['screen_wheel_center']);changes=[]
 for k in keys:
  frame=k['native_frame']
  if frame<73:
   ratio=(frame-64)/9;r=slerp(frame);screen=first_screen*(1-ratio)+last_screen*ratio;ry=r.apply(vertices);ty=-ry[:,1].min();translation=np.array([screen[0],ty,(screen[1]+ty*COS)/SIN]);k.update(rotation=r.as_quat().tolist(),translation=translation.tolist(),screen_wheel_center=screen.tolist(),roll_degrees=None,ground_minimum=float((ry+translation)[:,1].min()));changes.append(frame)
 times=np.array([k['local_tick']/25 for k in keys]);rotations=Rotation.from_quat([k['rotation']for k in keys]);interpolator=Slerp(times,rotations);subtimes=np.linspace(times[0],times[-1],35*64+1);native_pos=np.array([k['translation']for k in keys]);translations=[];corrections=[]
 for t in subtimes:
  r=interpolator(t);p=np.array([np.interp(t,times,native_pos[:,j])for j in range(3)]);minimum=float((r.apply(vertices)+p)[:,1].min());p+=np.array([0,-minimum,-minimum*COS/SIN]);translations.append(p);corrections.append(abs(minimum))
 raw=(source/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);prefix=bytes(binary)
 def acc(values,kind):
  while len(binary)%4:binary.append(0)
  a=np.array(values,dtype='<f4');view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=a.nbytes));binary.extend(a.tobytes());i=len(doc['accessors']);entry=dict(bufferView=view,componentType=5126,count=len(a),type=kind)
  if kind=='SCALAR':entry.update(min=[float(a.min())],max=[float(a.max())])
  doc['accessors'].append(entry);return i
 pos_time=acc(subtimes[:,None],'SCALAR');pos=acc(translations,'VEC3');rot_time=acc(times[:,None],'SCALAR');quat=acc(rotations.as_quat(),'VEC4');animation=doc['animations'][0]
 for ch in animation['channels']:
  path=ch['target']['path'];assert path in ['translation','rotation'];s=animation['samplers'][ch['sampler']];s.update(input=pos_time if path=='translation'else rot_time,output=pos if path=='translation'else quat,interpolation='LINEAR')
 doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*(-len(encoded)%4);binary+=b'\0'*(-len(binary)%4);assert binary[:len(prefix)]==prefix;result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary;dest=root/'receiver-early-trajectory-candidate-v1';dest.mkdir(exist_ok=False);(dest/'candidate.glb').write_bytes(result);m.update(status='PRIVATE early rigid receiver trajectory; source and full-motion contact qualification pending',parent_model_sha256=m['model_sha256'],model_sha256=hashlib.sha256(result).hexdigest(),keys=keys,early_native_frames_changed=changes,early_fit_sha256=hashlib.sha256((root/'receiver-early-full-pose-fit-v1/report.json').read_bytes()).hexdigest(),maximum_support_correction=max(corrections),translation_keys=len(translations));m.pop('support_refinement',None);m['limits']=['Frames64–72 interpolate the wheel-constrained64pose to the retained73pose. Intermediate source fits remain unverified.','Later native rotations and positions and all geometry/UV/image bytes preserved.','Ground support sampled at64substeps per interval; saved float32 audit still required.','Panel/cask motion is separate, not fully qualified; no whole-cart approval or continuous physical contact claim.'];(dest/'manifest.json').write_text(json.dumps(m,indent=2)+'\n');print(m['model_sha256'],max(corrections),flush=True)
if __name__=='__main__':main()

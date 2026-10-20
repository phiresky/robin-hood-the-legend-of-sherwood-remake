"""Export the fitted frame64 hypothesis as one static review pose, not a trajectory."""
import argparse,hashlib,json,struct
import numpy as np
from cart_motion_glb_survey import OUT

def main():
 p=argparse.ArgumentParser();p.add_argument('--fit-folder',default='receiver-early-pose-fit-v1');p.add_argument('--folder',default='receiver-early-pose-candidate-v1');p.add_argument('--all-parts',action='store_true');args=p.parse_args();root=OUT/'south-cart';source=root/'receiver-subframe-support-v3';manifest=json.loads((source/'manifest.json').read_text());fit=json.loads((root/args.fit_folder/'report.json').read_text());assert (fit.get('receiver_sha256')==manifest['model_sha256'] if 'receiver_sha256' in fit else fit['baseline_sha256']==manifest['source_model_sha256']);raw=(source/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==manifest['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=bytearray(raw[28+n:]);prefix=bytes(binary)
 def accessor(values,kind):
  while len(binary)%4:binary.append(0)
  values=np.array(values,dtype='<f4');view=len(doc['bufferViews']);doc['bufferViews'].append(dict(buffer=0,byteOffset=len(binary),byteLength=values.nbytes));binary.extend(values.tobytes());i=len(doc['accessors']);a=dict(bufferView=view,componentType=5126,count=len(values),type=kind)
  if kind=='SCALAR':a.update(min=[float(values.min())],max=[float(values.max())])
  doc['accessors'].append(a);return i
 time=accessor([[0]],'SCALAR');animation=doc['animations'][0]
 if args.all_parts:
  rig=animation['channels'][0]['target']['node'];selected=[i for i,node in enumerate(doc['nodes'])if 'mesh' in node];assert len(selected)==30;doc['nodes'][rig]['children']=selected
  for i in selected:doc['nodes'][i]['translation']=(-np.array(manifest['pivot'])).tolist()
  manifest['parts']=[doc['nodes'][i]['name']for i in selected];manifest['diagnostic_all_parts']=True
 for channel in animation['channels']:
  path=channel['target']['path'];assert path in ['translation','rotation'];sampler=animation['samplers'][channel['sampler']];sampler['input']=time;sampler['output']=accessor([fit[path]],'VEC3'if path=='translation'else'VEC4');sampler['interpolation']='LINEAR'
 doc['buffers'][0]['byteLength']=len(binary);encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*(-len(encoded)%4);binary+=b'\0'*(-len(binary)%4);assert binary[:len(prefix)]==prefix;result=struct.pack('<III',0x46546c67,2,28+len(encoded)+len(binary))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(binary),0x004e4942)+binary
 dest=root/args.folder;dest.mkdir(exist_ok=False);(dest/'candidate.glb').write_bytes(result);key=dict(next(k for k in manifest['keys']if k['native_frame']==64));key.update(rotation=fit['rotation'],translation=fit['translation'],roll_degrees=fit['fit_parameters'][0],screen_wheel_center=fit['fit_parameters'][-2:]);manifest.update(status='PRIVATE static frame64 source-fit hypothesis; NOT a motion delivery',parent_model_sha256=manifest['model_sha256'],model_sha256=hashlib.sha256(result).hexdigest(),keys=[key],limits=fit['limits']+['Single pose only. No trajectory or endpoint revision.']);manifest.pop('support_refinement',None);(dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(manifest['model_sha256'])
if __name__=='__main__':main()

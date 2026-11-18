"""Read saved receiver animation and check support at all dense intervals."""
import argparse,hashlib,json,struct
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation,Slerp
from cart_motion_glb_survey import OUT,load

def main():
 p=argparse.ArgumentParser();p.add_argument('--folder',required=True);args=p.parse_args();dest=OUT/'south-cart'/args.folder;m=json.loads((dest/'manifest.json').read_text());raw=(dest/'candidate.glb').read_bytes();assert hashlib.sha256(raw).hexdigest()==m['model_sha256'];n=struct.unpack_from('<I',raw,12)[0];doc=json.loads(raw[20:20+n]);binary=raw[28+n:];scope=json.loads((OUT/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];vertices=np.unique(np.concatenate([v for name,v,f in load(scope['family']['physical']['applied'][0])if name in m['parts']]),axis=0);vertices=vertices[ConvexHull(vertices).vertices]-m['pivot']
 def read(i,width):
  a=doc['accessors'][i];view=doc['bufferViews'][a['bufferView']];return np.frombuffer(binary,'<f4',a['count']*width,view.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,width).astype(float)
 channels={c['target']['path']:doc['animations'][0]['samplers'][c['sampler']]for c in doc['animations'][0]['channels']};tr=channels['translation'];qr=channels['rotation'];st=read(tr['input'],1)[:,0];sp=read(tr['output'],3);rt=read(qr['input'],1)[:,0];rq=read(qr['output'],4);rot=Slerp(rt,Rotation.from_quat(rq));minimum=np.inf;maximum=-np.inf;count=0
 for a,b in zip(st[:-1],st[1:]):
  for t in np.linspace(a,b,5):
   t=float(np.clip(t,rt[0],rt[-1]));pos=np.array([np.interp(t,st,sp[:,j])for j in range(3)]);y=float((rot(t).apply(vertices)+pos)[:,1].min());minimum=min(minimum,y);maximum=max(maximum,y);count+=1
 original=json.loads((OUT/'south-cart/receiver-subframe-support-v3/manifest.json').read_text());later=[k for k in m['keys']if k['native_frame']>=73];assert all(k['translation']==o['translation']and k['rotation']==o['rotation']for k,o in zip(later,[k for k in original['keys']if k['native_frame']>=73]));report=dict(model_sha256=m['model_sha256'],sample_count=count,minimum_y=minimum,maximum_y=maximum,pass_support=minimum>=-.001 and maximum<=.005,later_native_key_metadata_preserved=True,limits=['Finite sampled support audit; not continuous contact certification.','Frozen flat ground assumed. Other moving parts and source visibility require independent checks.']);(dest/'saved-ground-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
if __name__=='__main__':main()

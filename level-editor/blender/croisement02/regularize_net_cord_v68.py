"""Retain inherited sliver-face poses where cord fitting reverses their normals."""
import argparse,json,sys,struct,hashlib
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser();p.add_argument('base',type=Path);a=p.parse_args();B=a.base;sys.path.insert(0,str(B));from native_pose_v62 import NativePose
out=B/'motion-candidate-v68';out.mkdir(exist_ok=False);report=[]
for key in ['piege01e','piege01i']:
 old=NativePose(B/'motion-candidate-v65/transition'/(key+'.glb'));model=NativePose(B/'motion-candidate-v67'/(key+'.glb'));model.blob=bytearray(model.blob)
 def put(index,v):
  ac=model.g['accessors'][index];bv=model.g['bufferViews'][ac['bufferView']];view=np.ndarray((ac['count'],3),'<f4',buffer=model.blob,offset=bv.get('byteOffset',0)+ac.get('byteOffset',0),strides=(bv.get('byteStride',12),4));view[:]=v;ac['min']=view.min(0).tolist();ac['max']=view.max(0).tolist()
 name='Empty bag hanging cord'if key.endswith('e')else'Bag hanging cord'
 oldnode=next(n for n in old.g['nodes']if n.get('name')==name);newnode=next(n for n in model.g['nodes']if n.get('name')==name)
 op=old.g['meshes'][oldnode['mesh']]['primitives'][0];np_=model.g['meshes'][newnode['mesh']]['primitives'][0];fixed=set();history=[]
 for iteration in range(12):
  bad=set()
  for tick in np.arange(0,6.001,.25):
   aa=next(r for r in old.sample(tick)[0]if r['name']==name);bb=next(r for r in model.sample(tick)[0]if r['name']==name);ta=aa['vertices'][aa['faces']];tb=bb['vertices'][bb['faces']];na=np.cross(ta[:,1]-ta[:,0],ta[:,2]-ta[:,0]);nb=np.cross(tb[:,1]-tb[:,0],tb[:,2]-tb[:,0]);where=np.flatnonzero((na*nb).sum(1)<0)
   bad.update(map(int,bb['faces'][where].ravel()))
  history.append(dict(iteration=iteration,new_vertices=len(bad-fixed),total_flagged_vertices=len(bad)))
  if not bad:break
  fixed.update(bad)
  for j in [1,2]:
   v=model.read(np_['targets'][j]['POSITION']);v[list(fixed)]=old.read(op['targets'][j]['POSITION'])[list(fixed)];put(np_['targets'][j]['POSITION'],v)
 else:raise RuntimeError('Normal regularization did not converge')
 # Recompute the only changed normals after retaining the original sliver poses.
 base=model.read(np_['attributes']['POSITION']);faces=model.read(np_['indices']).astype(int).reshape(-1,3)
 for j in [1,2]:
  v=base+model.read(np_['targets'][j]['POSITION']);t=v[faces];n=np.zeros_like(v);c=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
  for k in range(3):np.add.at(n,faces[:,k],c)
  n/=np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-12);put(np_['targets'][j]['NORMAL'],n-model.read(np_['attributes']['NORMAL']))
 js=json.dumps(model.g,separators=(',',':')).encode();js+=b' '*((-len(js))%4);blob=model.blob;path=out/(key+'.glb');path.write_bytes(struct.pack('<III',0x46546c67,2,28+len(js)+len(blob))+struct.pack('<II',len(js),0x4e4f534a)+js+struct.pack('<II',len(blob),0x004e4942)+blob);row=dict(family=key,path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),retained_original_vertices=sorted(fixed),history=history,limitations=['Normal-screen convergence does not prove absence of self-intersection.']);report.append(row);print(row,flush=True)
(out/'report.json').write_text(json.dumps(dict(status='PRIVATE_SOURCE_CORD_WITH_ORIGINAL_SLIVER_POSES',models=report),indent=2)+'\n')

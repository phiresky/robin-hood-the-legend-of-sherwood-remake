"""Classify residual original surfaces against independent native source ownership."""
from pathlib import Path
import json,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';C=BASE/'connected-sprig-candidate-v10';source=BASE/'full-parent-attachment-context-v1/untouched-full-parent.glb';d,b=load(source);transforms={}
def walk(i,parent):
 transforms[i]=parent@matrix(d['nodes'][i])
 for child in d['nodes'][i].get('children',[]):walk(child,transforms[i])
for i in d['scenes'][d.get('scene',0)]['nodes']:walk(i,np.eye(4))
W=transforms[34];r=np.deg2rad(35);channel=next(c for c in d['animations'][0]['channels']if c['target']['node']==34);sam=d['animations'][0]['samplers'][channel['sampler']];times=arr(d,b,sam['input']).ravel();weights=arr(d,b,sam['output']).reshape(len(times),-1)
y,x=np.mgrid[9:40,490:526];points=np.c_[x.ravel()+.5,y.ravel()+.5];rows=[]
for primitive,triangle in [(0,467),(0,981),(2,4928),(2,5740)]:
 p=d['meshes'][13]['primitives'][primitive];ids=arr(d,b,p['indices']).reshape(-1,3)[triangle];base=arr(d,b,p['attributes']['POSITION'])[ids];phases=[]
 for frame in range(14):
  pos=base.astype(float)
  for target,w in zip(p.get('targets',[]),weights[frame]):pos+=arr(d,b,target['POSITION'])[ids]*w
  world=(np.c_[pos,np.ones(3)]@W.T)[:,:3];q=np.c_[world[:,0],world[:,2]*np.sin(r)-world[:,1]*np.cos(r),world[:,1]*np.sin(r)+world[:,2]*np.cos(r)];u,v=q[1,:2]-q[0,:2],q[2,:2]-q[0,:2];delta=points-q[0,:2];den=np.linalg.det(np.stack([u,v]));a=(delta[:,0]*v[1]-delta[:,1]*v[0])/den;c=(u[0]*delta[:,1]-u[1]*delta[:,0])/den;inside=(a>=0)&(c>=0)&(a+c<=1)
  native=np.array(Image.open(BASE/f'temporal-v3-diagnostic-input/input/independent-native-windows/frame-{frame:02}-source-window.png'))[:,:,3].ravel()>0
  phases.append(dict(frame=frame,art_depth_vertices=q.tolist(),owner_centers=points[inside&native].tolist(),background_centers=points[inside&~native].tolist(),vertices_outside_fixed_window=bool(((q[:,0]<490)|(q[:,0]>526)|(q[:,1]<9)|(q[:,1]>40)).any())))
 rows.append(dict(original_primitive=primitive,original_triangle=triangle,phases=phases))
(C/'residual-surface-native-ownership.json').write_text(json.dumps(dict(status='INDEPENDENT_NATIVE_ROLE_CLASSIFICATION',source_sha256=sha(source),rows=rows,limits=['Pixel-center classification within unchanged36x31 nativewindow; no native proof outside it.','A face with mixed owner/background roles cannot be reassigned wholesale based on the single mismatching pixel.']),indent=2)+'\n')
print([(r['original_primitive'],r['original_triangle'],sum(len(p['owner_centers'])for p in r['phases']),sum(len(p['background_centers'])for p in r['phases']),any(p['vertices_outside_fixed_window']for p in r['phases']))for r in rows])

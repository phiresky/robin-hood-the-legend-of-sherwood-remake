"""Quantify source coverage and inherited depth for the proposed support axis."""
from pathlib import Path
import json,numpy as np
from PIL import Image
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';O=B/'support-depth-diagnosis-v1';O.mkdir(exist_ok=False)
a=json.loads((B/'source-annotation-v2/annotation.json').read_text());q=json.loads((B/'qualification.json').read_text())['rows'][0]['art']['states'];sources=[q['initial']['frames'][0],*q['transition']['frames']];r=np.deg2rad(35);rows=[]
for guide,source in zip(a['rows'],sources):
 phase=guide['phase'];path=B/'private-phase-exports-v1/exports-v1'/f'01-{phase}.glb';d,b=load(path);n=d['nodes'][0];W=matrix(n);p=next(p for p in d['meshes'][n['mesh']]['primitives']if p['material']==0);v=arr(d,b,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@W.T)[:,:3];v=np.c_[v[:,0],v[:,2]*np.sin(r)-v[:,1]*np.cos(r),v[:,1]*np.sin(r)+v[:,2]*np.cos(r)];ids=arr(d,b,p['indices']).reshape(-1,3);t=v[ids];lo=t[:,:,:2].min(1);hi=t[:,:,:2].max(1)
 im=np.array(Image.open(B/'downstream'/source['image']['path']).convert('RGBA'));rgb=im[:,:,:3].astype(np.uint16);key=(rgb[:,:,0]>>3)<<11|(rgb[:,:,1]>>2)<<5|(rgb[:,:,2]>>3);mask=(key!=0x7c0)&(key!=31)&(im[:,:,3]>0);axis=np.array(guide['inferred_branch_axis'],float);samples=[]
 for j,(start,end)in enumerate(zip(axis,axis[1:])):
  count=max(2,int(np.ceil(np.linalg.norm(end-start))))
  for ratio in np.linspace(0,1,count,endpoint=j==len(axis)-2):
   point=start+(end-start)*ratio;pixel=np.floor(point-np.array(source['top_left'])).astype(int);observed=bool(0<=pixel[0]<mask.shape[1]and 0<=pixel[1]<mask.shape[0]and mask[pixel[1],pixel[0]])
   use=np.flatnonzero((lo[:,0]<=point[0])&(hi[:,0]>=point[0])&(lo[:,1]<=point[1])&(hi[:,1]>=point[1]));hits=[]
   for k in use:
    tri=t[k];mat=np.stack([tri[1,:2]-tri[0,:2],tri[2,:2]-tri[0,:2]],axis=1)
    if abs(np.linalg.det(mat))<1e-9:continue
    u,w=np.linalg.solve(mat,point-tri[0,:2])
    if u>=-1e-7 and w>=-1e-7 and u+w<=1+1e-7:hits.append(float((1-u-w)*tri[0,2]+u*tri[1,2]+w*tri[2,2]))
   samples.append(dict(art=point.tolist(),native_body=observed,inherited_front_depth=max(hits)if hits else None))
 rows.append(dict(phase=phase,model=dict(path=str(path),sha256=sha(path)),axis_samples=samples,outside_source_body=sum(not p['native_body']for p in samples),without_inherited_front_depth=sum(p['inherited_front_depth']is None for p in samples)))
(O/'report.json').write_text(json.dumps(dict(status='SUPPORT_AXIS_DIAGNOSIS_NOT_GEOMETRY_APPROVAL',rows=rows,limits=['Inherited mesh depth is a prior inference, not observed physical truth.','Proposed axis must remain a connected branch and not follow every dither pixel.','Samples outside native body identify where hypothetical support would be exposed; no alpha trimming authorized.']),indent=2)+'\n');print([(r['phase'],r['outside_source_body'],r['without_inherited_front_depth'],len(r['axis_samples']))for r in rows])

"""Prepare a coarse connected support from source bands and disclosed prior depth."""
from pathlib import Path
import json,numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';a=json.loads((B/'source-annotation-v3/annotation.json').read_text());r=np.deg2rad(35);out=B/'support-prototype-specs-v1';out.mkdir(exist_ok=False)
for row in a['rows']:
 phase=row['phase'];path=B/'private-phase-exports-v1/exports-v1'/f'01-{phase}.glb';d,b=load(path);p=next(p for p in d['meshes'][0]['primitives']if p['material']==0);v=arr(d,b,p['attributes']['POSITION']);v=(np.c_[v,np.ones(len(v))]@matrix(d['nodes'][0]).T)[:,:3];q=np.c_[v[:,0],v[:,2]*np.sin(r)-v[:,1]*np.cos(r),v[:,1]*np.sin(r)+v[:,2]*np.cos(r)];axis=[];evidence=[]
 for point in row['inferred_branch_axis']:
  distance=np.linalg.norm(q[:,:2]-point,axis=1);near=np.flatnonzero(distance<=distance.min()+.6);depth=float(np.median(q[near,2]));axis.append([*point,depth-2]);evidence.append(dict(art=point,inherited_front_depth=depth,nearest_source_vertex_distance=float(distance.min()),branch_center_depth=depth-2))
 controls=[]
 for i,(start,end)in enumerate(zip(axis,axis[1:])):
  radius=1.25-i*.11;controls.append(dict(name=f'continuous support section{i}',start=start,end=end,half_width=radius,half_depth=radius))
 points=np.array(axis);spec=dict(output=f'level-editor/work/active/croisement02/profile01-current-input-v1/support-{phase}-prototype-v1',controls=controls,union_sharpness=5,grid_step=.65,grid_bounds=np.c_[points.min(0)-4,points.max(0)+4].tolist(),source_interpretation='Private right-anchored cantilever support hypothesis. Axis follows coarse native foliage band, center sits within the inherited4-unit foliage thickness; no view-ray adjustment for pixel matching. Existing front artwork and canonical Tree00 remain untouched.',inherited_model=dict(path=str(path),sha256=sha(path)),axis_depth_evidence=evidence,limits=['Bare support only, not final foliage reconstruction.','Prior mesh depth remains inference.','Native holes and actual receiver/crown contact need independent qualification.','Four physical poses are authored independently; native timing unchanged.']);(out/f'{phase}.json').write_text(json.dumps(spec,indent=2)+'\n')
print(out)

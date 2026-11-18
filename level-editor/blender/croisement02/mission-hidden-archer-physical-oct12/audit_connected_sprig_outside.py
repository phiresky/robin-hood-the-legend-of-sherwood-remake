"""Check whether retained outer triangles cover the receiver's diagnosed gaps."""
from pathlib import Path
import json, sys, numpy as np
from build_retained_receiver_leaf_proof import load, arr
from qualify import matrix
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02'/(sys.argv[1] if len(sys.argv)>1 else 'connected-sprig-candidate-v2')
def cross(a,b): return a[...,0]*b[...,1]-a[...,1]*b[...,0]
def covered(triangles,points):
    hit=np.zeros(len(points),bool)
    for a,b,c in triangles:
        den=cross(b-a,c-a)
        if abs(den)<1e-12: continue
        u=cross(points-a,c-a)/den;v=cross(b-a,points-a)/den
        hit|=(u>=-1e-7)&(v>=-1e-7)&(u+v<=1+1e-7)
    return hit
rows=[];angle=np.deg2rad(35)
for row in json.loads((BASE/'saved-topology-material-pose-audit.json').read_text())['rows']:
    frame=row['frame'];d,b=load(BASE/f'frame-{frame:02}.glb')
    sampler=d['animations'][0]['samplers'][0];times=arr(d,b,sampler['input']).ravel()
    weights=arr(d,b,sampler['output']).reshape(len(times),-1)[frame]
    points=np.array(row['receiver_missing_positions']).reshape(-1,2);hit=np.zeros(len(points),bool)
    for primitive in d['meshes'][2]['primitives']:
        positions=arr(d,b,primitive['attributes']['POSITION']).astype(float)
        for target,weight in zip(primitive.get('targets',[]),weights):positions+=arr(d,b,target['POSITION'])*weight
        world=(np.c_[positions,np.ones(len(positions))]@matrix(d['nodes'][2]).T)[:,:3]
        screen=np.c_[world[:,0],world[:,2]*np.sin(angle)-world[:,1]*np.cos(angle)]
        indices=arr(d,b,primitive['indices']).reshape(-1,3) if 'indices' in primitive else np.arange(len(positions)).reshape(-1,3)
        hit|=covered(screen[indices],points)
    rows.append(dict(frame=frame,receiver_body_missing=len(points),covered_by_retained_outside_geometry=int(hit.sum()),remaining_receiver_geometry_missing=int((~hit).sum()),remaining_positions=points[~hit].tolist(),owner_geometry_missing=row['owner_geometry_missing']))
report=dict(status='COVERAGE_GAPS_REMAIN_DIAGNOSTIC_ONLY',rows=rows,limits=['Only projected triangle coverage; texture alpha/depth/draw roles are not tested.','Fixed untouched-comparator native scope is unchanged.'])
(BASE/'outside-complement-coverage.json').write_text(json.dumps(report,indent=2)+'\n')
print([(r['frame'],r['owner_geometry_missing'],r['remaining_receiver_geometry_missing']) for r in rows])

"""Direct closed tessellation of the same inferred contact-layer ellipsoids."""
from pathlib import Path
from collections import Counter
import json
import numpy as np
ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1'
for path in sorted((BASE/'contact-physical-plan-v1').glob('*-*.json')):
    if path.name=='source-and-depth-plan.json':continue
    spec=json.loads(path.read_text());assert len(spec['controls'])==1
    control=spec['controls'][0];assert control['kind']=='ellipsoid'
    a,b=np.array(control['start']),np.array(control['end']);center=(a+b)/2
    axis=b-a;length=np.linalg.norm(axis);axis/=length
    side=np.cross(axis,[0,0,1]);side/=np.linalg.norm(side);normal=np.cross(axis,side)
    major=length/2+.5;width=control['half_width'];depth=control['half_depth']
    rings,segments=16,32;vertices=[center+axis*major]
    for ring in range(1,rings):
        theta=np.pi*ring/rings
        for segment in range(segments):
            phi=2*np.pi*segment/segments
            vertices.append(center+axis*major*np.cos(theta)+side*width*np.sin(theta)*np.cos(phi)+normal*depth*np.sin(theta)*np.sin(phi))
    vertices.append(center-axis*major);faces=[];bottom=len(vertices)-1
    for segment in range(segments):
        nxt=(segment+1)%segments;faces.append([0,1+segment,1+nxt])
        for ring in range(rings-2):
            first=1+ring*segments;second=first+segments
            faces.extend([[first+segment,second+segment,second+nxt],[first+segment,second+nxt,first+nxt]])
        last=1+(rings-2)*segments;faces.append([last+segment,bottom,last+nxt])
    vertices=np.array(vertices);faces=np.array(faces);tri=vertices[faces]
    signed=np.sum(np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])))/6
    if signed<0:faces=faces[:,::-1]
    edges=Counter(tuple(sorted((int(a),int(b))))for face in faces for a,b in zip(face,np.roll(face,-1)))
    assert set(edges.values())=={2};tri=vertices[faces];area=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1);assert area.min()>1e-8
    out=BASE/'contact-prototype-v2'/path.stem;out.mkdir(parents=True,exist_ok=False)
    angle=np.deg2rad(35);world=np.c_[vertices[:,0],-np.cos(angle)*vertices[:,1]+np.sin(angle)*vertices[:,2],np.sin(angle)*vertices[:,1]+np.cos(angle)*vertices[:,2]]
    np.savez(out/'solid-mesh.npz',art_depth_vertices=vertices,vertices=world,triangles=faces)
    (out/'topology.json').write_text(json.dumps(dict(status='PRIVATE_CLOSED_ELLIPSOID',vertices=len(vertices),triangles=len(faces),closed_components=1,boundary_edges=0,nonmanifold_edges=0,minimum_double_area=float(area.min()),interpretation='Exact same analytic ellipsoid axes as initial implicit prototype, sampled directly with32segments/16latitude intervals. No pixel-driven geometry.',spec=spec),indent=2)+'\n')
    print(path.stem,len(faces))

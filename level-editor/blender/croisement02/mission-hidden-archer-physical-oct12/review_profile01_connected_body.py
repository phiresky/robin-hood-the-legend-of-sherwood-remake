"""Evaluate the main inferred foliage body; disclose subvoxel tip pruning."""
from pathlib import Path
import json,hashlib
from collections import Counter
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';source=B/'foliage-group-initial-prototype-v6';OUT=B/'foliage-group-initial-prototype-v7';OUT.mkdir(exist_ok=False);mesh=source/'failed-disconnected-mesh.npz';data=np.load(mesh);v=data['art_depth_vertices'];faces=data['triangles'];labels=data['component_ids'];ids,counts=np.unique(labels,return_counts=True);main=int(ids[np.argmax(counts)]);spec=json.loads((B/'foliage-group-specs-v1/initial-v6.json').read_text());discarded=[]
for label,count in zip(ids,counts):
 if label==main:continue
 points=v[labels==label];extent=np.ptp(points,axis=0);assert count<=32 and np.linalg.norm(extent)<=3*spec['grid_step'];discarded.append(dict(component=int(label),vertices=int(count),bounds=[points.min(0).tolist(),points.max(0).tolist()],extent_diagonal=float(np.linalg.norm(extent))))
assert sum(r['vertices']for r in discarded)/len(v)<.001
keep=labels==main;assert np.all(keep[faces].all(1)|(~keep[faces]).all(1));faces=faces[keep[faces].all(1)];mapping=np.full(len(v),-1,int);mapping[keep]=np.arange(keep.sum());faces=mapping[faces];v=v[keep];edges=Counter(tuple(sorted((int(a),int(b))))for f in faces for a,b in zip(f,np.roll(f,-1)));assert set(edges.values())=={2};t=v[faces];area=np.linalg.norm(np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0]),axis=1);assert area.min()>1e-12
angle=np.deg2rad(35);world=np.c_[v[:,0],-np.cos(angle)*v[:,1]+np.sin(angle)*v[:,2],np.sin(angle)*v[:,1]+np.cos(angle)*v[:,2]];np.savez(OUT/'solid-mesh.npz',vertices=world,art_depth_vertices=v,triangles=faces)
with (OUT/'solid-mesh.obj').open('w')as out:
 for p in world:out.write('v '+' '.join(map(str,p))+'\n')
 for f in faces:out.write('f '+' '.join(str(int(i)+1)for i in f)+'\n')
fig=plt.figure(figsize=(12,9));views=[(90,-90,'Original camera / art plane'),(25,-55,'Oblique front'),(15,35,'Side / depth'),(-25,120,'Underside')];local=v-v.mean(0);span=np.ptp(local,axis=0);mid=(local.min(0)+local.max(0))/2
for i,(elev,azim,title)in enumerate(views):
 ax=fig.add_subplot(2,2,i+1,projection='3d');ax.add_collection3d(Poly3DCollection(local[faces],facecolor='#9caa76',edgecolor='none'))
 for setter,j in [(ax.set_xlim,0),(ax.set_ylim,1),(ax.set_zlim,2)]:setter(mid[j]-span[j]/2,mid[j]+span[j]/2)
 ax.set_box_aspect(span.copy());ax.view_init(elev,azim);ax.set_title(title)
fig.tight_layout();fig.savefig(OUT/'solid-oblique-cpu.png',dpi=140);plt.close(fig);report=dict(status='PRIVATE_INFERRED_BODY_VISUAL_REVIEW_PENDING',source=dict(path=str(mesh),sha256=hashlib.sha256(mesh.read_bytes()).hexdigest()),vertices=len(v),triangles=len(faces),closed_components=1,boundary_edges=0,nonmanifold_edges=0,minimum_double_area=float(area.min()),discarded_numerical_islands=discarded,limits=['Only tiny underresolved inferred tip islands pruned, not substantial foliage clumps. Full failed source mesh preserved.','No known source pixels or approved geometry were removed; source art has not yet been mapped to this private hypothesis.','Native source coverage, actual Tree00 context and saved material views still required.','No geometry or texture approval.']);(OUT/'topology-and-interpretation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

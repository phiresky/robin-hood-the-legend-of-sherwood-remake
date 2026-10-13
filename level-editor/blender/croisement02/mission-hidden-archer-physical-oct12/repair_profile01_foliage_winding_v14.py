"""Orient every shared edge consistently without changing source-supported positions."""
from pathlib import Path
from collections import deque
import json,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=BASE/'eight-clusters-oriented-v14';OUT.mkdir(exist_ok=False);records=[];reports=[]
for label,folder in [('initial-v11','eight-clusters-v11'),('initial-v13','eight-clusters-source-margin-v13')]:
 source=BASE/folder/'initial/solid-mesh.npz';d=np.load(source);v=d['art_depth_vertices'];t=d['triangles'];n=len(t);edges=np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]);owner=np.tile(np.arange(n),3);slot=np.repeat(np.arange(3),n);order=np.lexsort((np.max(edges,1),np.min(edges,1)));edgepairs=edges[order].reshape(-1,2,2);assert np.all(np.sort(edgepairs[:,0],1)==np.sort(edgepairs[:,1],1));pairs=owner[order].reshape(-1,2);slots=slot[order].reshape(-1,2);same=np.all(edgepairs[:,0]==edgepairs[:,1],1);neighbor=np.empty((n,3),int);parity=np.empty((n,3),bool)
 for side in [0,1]:neighbor[pairs[:,side],slots[:,side]]=pairs[:,1-side];parity[pairs[:,side],slots[:,side]]=same
 flip=np.full(n,-1,np.int8);flip[0]=0;queue=deque([0])
 while queue:
  i=queue.popleft()
  for j,p in zip(neighbor[i],parity[i]):
   want=int(flip[i])^int(p)
   if flip[j]<0:flip[j]=want;queue.append(j)
   else:assert flip[j]==want,'Non-orientable surface'
 assert np.all(flip>=0);fixed=t.copy();fixed[flip==1]=fixed[flip==1][:,[0,2,1]];tri=v[fixed];volume=float(np.einsum('ij,ij->i',tri[:,0],np.cross(tri[:,1],tri[:,2])).sum()/6)
 if volume<0:fixed=fixed[:,[0,2,1]];flip=1-flip;volume=-volume
 e=np.concatenate([fixed[:,[0,1]],fixed[:,[1,2]],fixed[:,[2,0]]]);order=np.lexsort((np.max(e,1),np.min(e,1)));p=e[order].reshape(-1,2,2);assert np.all(p[:,0]==p[:,1,::-1]);dest=OUT/label;dest.mkdir();np.savez(dest/'solid-mesh.npz',vertices=d['vertices'],art_depth_vertices=v,triangles=fixed)
 topology=json.loads((source.parent/'topology-and-interpretation.json').read_text());topology['orientation_repair']=dict(method='Connected shared-edge propagation, then positive signed volume',original_inconsistent_edges=int(same.sum()),flipped_faces=int(flip.sum()),remaining_inconsistent_edges=0,signed_volume=volume,vertices_unchanged=True,face_vertex_sets_unchanged=True);(dest/'topology-and-interpretation.json').write_text(json.dumps(topology,indent=2)+'\n');record=json.loads((BASE/folder/'inputs.json').read_text())['rows'][0];record['phase']=label;records.append(record);reports.append(dict(phase=label,source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),**topology['orientation_repair']))
(OUT/'inputs.json').write_text(json.dumps(dict(rows=records),indent=2)+'\n');(OUT/'winding-repair.json').write_text(json.dumps(dict(status='ORIENTED_CLOSED_MESH_REQUIRES_SOURCE_AND_VISUAL_REVIEW',rows=reports),indent=2)+'\n');print(json.dumps(reports))

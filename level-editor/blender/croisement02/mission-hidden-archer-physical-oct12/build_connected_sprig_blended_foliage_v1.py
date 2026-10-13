"""Private connected solid sprig interpretation; no production asset replacement."""
from pathlib import Path
import json, hashlib, argparse
import numpy as np
from scipy.special import logsumexp
from collections import Counter, defaultdict
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'level-editor/work/active/croisement02/connected-sprig-prototype-v1'

def main():
 global OUT
 parser=argparse.ArgumentParser();parser.add_argument('--spec');args=parser.parse_args();spec=json.loads(Path(args.spec).read_text()) if args.spec else None
 if spec:OUT=ROOT/spec['output']
 OUT.mkdir(exist_ok=True)
 assert not (OUT/'solid-mesh.npz').exists()
 # Coordinates are original-art horizontal, vertical, then camera depth.
 # Depth traces the local receiver envelope; no uniform camera-facing offset.
 controls=[('attachment',[498.5,21,963],[503,20,954],.8,.9),('lower stem',[503,20,954],[508,23,945],.65,.8),('terminal stem',[508,23,945],[513,25.5,936],.4,.65),('upper fork',[503,20,954],[507.5,17.5,946],.5,.7),('upper foliage',[503.5,19.6,953],[507.5,17.4,946],1.65,2.1),('lower foliage',[504,22,952],[512.7,25.5,937],2.5,3.1)]
 if spec:controls=[(r['name'],r['start'],r['end'],r['half_width'],r['half_depth'])for r in spec['controls']]
 def field_chunk(points):
  ds=[]
  for name,a,b,width,depth in controls:
   a,b=np.array(a,dtype=float),np.array(b,dtype=float);mid=(a+b)/2;tangent=b-a;length=np.linalg.norm(tangent);tangent/=length
   side=np.cross(tangent,[0,0,1]);side/=np.linalg.norm(side);normal=np.cross(tangent,side)
   delta=points-mid
   definition=next((r for r in spec['controls'] if r['name']==name),{}) if spec else {}
   if definition.get('kind')=='tapered-branch':
    fraction=np.clip(((points-a)@tangent)/length,0,1)
    closest=a+fraction[:,None]*(b-a)
    radius=width+(definition.get('end_radius',width)-width)*fraction
    ds.append(np.linalg.norm(points-closest,axis=1)-radius)
   elif definition.get('kind')=='tapered-leaf':
    roll=np.deg2rad(definition.get('roll_deg',0));side,normal=side*np.cos(roll)+normal*np.sin(roll),normal*np.cos(roll)-side*np.sin(roll)
    along=delta@tangent/(length/2);taper=np.maximum(0,1-np.abs(along))**.7
    camber=definition.get('camber',.2)*np.maximum(0,1-along**2)
    radial=np.sqrt((delta@side/width)**2+((delta@normal-camber)/depth)**2)
    ds.append(np.maximum((radial-taper)*min(width,depth),(np.abs(along)-1)*length/2))
   else:
    q=np.stack([delta@tangent/(length/2+.5),delta@side/width,delta@normal/depth],axis=-1)
    ds.append((np.linalg.norm(q,axis=-1)-1)*min(width,depth))
  # Smooth union makes welded branch junctions, not intersecting independent shells.
  sharpness=spec.get('union_sharpness',5) if spec else 5
  if spec and 'foliage_union_sharpness' in spec:
   leaf_ids=[i for i,r in enumerate(spec['controls']) if r.get('kind')=='ellipsoid']
   leaf_k=spec['foliage_union_sharpness']
   foliage=-logsumexp(-np.array([ds[i] for i in leaf_ids])*leaf_k,axis=0)/leaf_k
   ds=[d for i,d in enumerate(ds) if i not in leaf_ids]+[foliage]
  return -logsumexp(-np.array(ds)*sharpness,axis=0)/sharpness
 def field(points):
  # Bound temporary field storage independently of the total mesh resolution.
  batch=50000
  return np.concatenate([field_chunk(points[i:i+batch])for i in range(0,len(points),batch)])
 step=spec.get('grid_step',.35) if spec else .45;bounds=spec['grid_bounds'] if spec else [(495,517),(13,30),(930,969)];axes=[np.arange(a,b+step,step)for a,b in bounds]
 grid=np.stack(np.meshgrid(*axes,indexing='ij'),axis=-1);shape=grid.shape[:3];points=grid.reshape(-1,3);f=field(points);index=np.arange(len(points)).reshape(shape)
 offsets=[(0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)]
 corners=np.stack([index[x:x+shape[0]-1,y:y+shape[1]-1,z:z+shape[2]-1].ravel()for x,y,z in offsets],axis=1)
 active=corners[(f[corners].min(1)<0)&(f[corners].max(1)>0)]
 tetra=[(0,1,2,6),(0,2,3,6),(0,3,7,6),(0,7,4,6),(0,4,5,6),(0,5,1,6)]
 vertices=[];faces=[];edge_cache={}
 def cut(a,b):
  key=tuple(sorted((int(a),int(b))))
  if key not in edge_cache:
   edge_cache[key]=len(vertices);vertices.append(points[a]+(points[b]-points[a])*f[a]/(f[a]-f[b]))
  return edge_cache[key]
 for cell in active:
  for tet in tetra:
   ids=cell[list(tet)];inside=ids[f[ids]<0];outside=ids[f[ids]>=0]
   if len(inside) in [0,4]:continue
   cuts=[cut(a,b)for a in inside for b in outside]
   if len(cuts)==3:faces.append(cuts)
   else:faces.extend([[cuts[0],cuts[1],cuts[3]],[cuts[0],cuts[3],cuts[2]]])
 v=np.array(vertices);t=np.array(faces)
 # Tetrahedra meeting an almost-zero grid sample can name the same crossing
 # through different grid edges. Weld only sub-microunit numerical coincidences.
 original_vertex_count=len(v);_,first,inverse=np.unique(np.round(v,6),axis=0,return_index=True,return_inverse=True);welded=v[first];maximum_weld_distance=float(np.linalg.norm(v-welded[inverse],axis=1).max());assert maximum_weld_distance<2e-6;t=inverse[t];keep=(t[:,0]!=t[:,1])&(t[:,1]!=t[:,2])&(t[:,2]!=t[:,0]);collapsed_faces=int((~keep).sum());t=t[keep];v=welded
 tri=v[t];norm=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);area=np.linalg.norm(norm,axis=1);assert area.min()>1e-12
 norm/=area[:,None];centers=tri.mean(1);flip=field(centers+norm*.01)<field(centers-norm*.01);t[flip]=t[flip][:,[0,2,1]]
 edges=Counter(tuple(sorted((int(a),int(b))))for face in t for a,b in zip(face,np.roll(face,-1)));assert set(edges.values())=={2}
 adj=defaultdict(set)
 for a,b in edges:adj[a].add(b);adj[b].add(a)
 seen=set();components=0;component_vertices=[];pruned_numerical_islands=[]
 for a in range(len(v)):
  if a in seen:continue
  components+=1;stack=[a];seen.add(a);members=[a]
  while stack:
   for b in adj[stack.pop()]-seen:seen.add(b);stack.append(b);members.append(b)
  component_vertices.append(members)
 if components!=1:
  labels=np.empty(len(v),dtype=int)
  parts=[]
  for i,members in enumerate(component_vertices):
   labels[members]=i;points=v[members];parts.append(dict(index=i,vertices=len(members),bounds=[points.min(0).tolist(),points.max(0).tolist()]))
  np.savez(OUT/'failed-disconnected-mesh.npz',art_depth_vertices=v,triangles=t,component_ids=labels)
  (OUT/'failure-topology.json').write_text(json.dumps(dict(status='FAIL_DISCONNECTED_COMPONENTS',components=parts),indent=2)+'\n')
 if components!=1 and spec and spec.get('prune_subvoxel_islands',False):
  main=max(range(len(component_vertices)),key=lambda i:len(component_vertices[i]))
  for i,members in enumerate(component_vertices):
   if i==main:continue
   extent=np.ptp(v[members],axis=0)
   assert len(members)<=32 and np.linalg.norm(extent)<=3*step
   pruned_numerical_islands.append(parts[i])
  assert sum(p['vertices']for p in pruned_numerical_islands)/len(v)<.001
  selected=np.zeros(len(v),dtype=bool);selected[component_vertices[main]]=True
  assert np.all(selected[t].all(1)|(~selected[t]).all(1))
  t=t[selected[t].all(1)];remap=np.full(len(v),-1,int);remap[selected]=np.arange(selected.sum());v=v[selected];t=remap[t]
  edges=Counter(tuple(sorted((int(a),int(b))))for face in t for a,b in zip(face,np.roll(face,-1)));assert set(edges.values())=={2};components=1
 assert components==1
 # Convert to glTF/world axes. This conversion does not change physical shape.
 angle=np.deg2rad(35);world=np.c_[v[:,0],-np.cos(angle)*v[:,1]+np.sin(angle)*v[:,2],np.sin(angle)*v[:,1]+np.cos(angle)*v[:,2]]
 np.savez(OUT/'solid-mesh.npz',vertices=world,triangles=t,art_depth_vertices=v)
 with (OUT/'solid-mesh.obj').open('w')as out:
  for p in world:out.write('v '+' '.join(map(str,p))+'\n')
  for face in t:out.write('f '+' '.join(str(int(i)+1)for i in face)+'\n')
 fig=plt.figure(figsize=(12,9));views=[(90,-90,'Original camera / art plane'),(25,-55,'Oblique front'),(15,35,'Side / depth'),(-25,120,'Underside')]
 for i,(elev,azim,title)in enumerate(views):
  ax=fig.add_subplot(2,2,i+1,projection='3d');local=v-v.mean(0);poly=Poly3DCollection(local[t],facecolor='#9caa76',edgecolor='none');ax.add_collection3d(poly);span=np.ptp(local,axis=0);mid=(local.max(0)+local.min(0))/2
  for setter,j in [(ax.set_xlim,0),(ax.set_ylim,1),(ax.set_zlim,2)]:setter(mid[j]-span[j]/2,mid[j]+span[j]/2)
  ax.set_box_aspect(span);ax.view_init(elev,azim);ax.set_xlabel('Art X');ax.set_ylabel('Art Y');ax.set_zlabel('Inferred depth');ax.set_title(title)
 fig.tight_layout();fig.savefig(OUT/'solid-oblique-cpu.png',dpi=150);plt.close(fig)
 report=dict(status='PRIVATE_SOLID_PROTOTYPE_REQUIRES_VISUAL_REVIEW',pruned_numerical_islands=pruned_numerical_islands,numerical_weld=dict(original_vertices=original_vertex_count,vertices_after=len(v),collapsed_zero_width_faces=collapsed_faces,maximum_position_delta=maximum_weld_distance),vertices=len(v),triangles=len(t),closed_components=components,boundary_edges=0,nonmanifold_edges=0,minimum_double_triangle_area=float(area.min()),art_depth_bounds=[v.min(0).tolist(),v.max(0).tolist()],controls=[dict(name=n,start=a,end=b,half_width=w,half_depth=d)for n,a,b,w,d in controls],method='Smooth implicit union of tapered stem and cambered volumetric leaf lobes, extracted with conforming shared-edge tetrahedra. No independent pixel geometry.',receiver='Not modified or re-exported. Existing immutable comparator remains separate; integration deferred until shape review.',source_interpretation='Upper diagonal leafy tip and lower-right leafy sprig join near art (503,20). Dither holes are artwork, not topological holes. Attachment and 3D depth are inferred from nearby receiver envelope; exact branch attachment is not proven.',limitations=['Solid prototype only; no texture or 14-frame fidelity qualification.','Depth is inferred, changes original depth diagnostic, and requires geometry review.','Receiver contact and intersections not yet audited.','No claim of exact native owner coverage until approved material and pose integration.'],references=['leicester-southeast-cottage-tree','leicester-moat-bank-tree'])
 if spec:report.update(source_interpretation=spec['source_interpretation'],specification=spec,receiver='Scoped foliage receiver reconstruction separately pending; unchanged source remains immutable. This owner-cluster solid is not yet integrated.')
 (OUT/'topology-and-interpretation.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
if __name__=='__main__':main()

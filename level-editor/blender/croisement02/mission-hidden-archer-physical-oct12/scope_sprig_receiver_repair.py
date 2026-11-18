"""Read-only provenance and smallest declared neighborhood for receiver repair."""
from pathlib import Path
import json,numpy as np
from build_retained_receiver_leaf_proof import load,arr,sha
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02';OUT=BASE/'connected-sprig-prototype-v1';source=BASE/'full-parent-attachment-context-v1/untouched-full-parent.glb';d,b=load(source)
r=np.deg2rad(35);W=np.array([[1,0,0,434],[0,0,1,0],[0,-1,0,741],[0,0,0,1]],float)
def project(p):
 w=(np.c_[p,np.ones(len(p))]@W.T)[:,:3];return np.c_[w[:,0],w[:,2]*np.sin(r)-w[:,1]*np.cos(r),w[:,1]*np.sin(r)+w[:,2]*np.cos(r)]
def clip(poly,axis,value,greater):
 result=[]
 for a,c in zip(poly,np.roll(poly,-1,axis=0)):
  ia=(a[axis]>=value)if greater else(a[axis]<=value);ic=(c[axis]>=value)if greater else(c[axis]<=value)
  if ia:result.append(a)
  if ia!=ic:result.append(a+(c-a)*(value-a[axis])/(c[axis]-a[axis]))
 return np.array(result)
box=[497,14,515,29];rows=[]
for mesh in [13,14,15]:
 for pi,p in enumerate(d['meshes'][mesh]['primitives']):
  q=project(arr(d,b,p['attributes']['POSITION']));tris=q[arr(d,b,p['indices']).reshape(-1,3)];ids=[]
  for i,t in enumerate(tris):
   if (t[:,:2].max(0)<box[:2]).any()or(t[:,:2].min(0)>box[2:]).any():continue
   poly=t
   for ax,value,g in [(0,box[0],True),(0,box[2],False),(1,box[1],True),(1,box[3],False)]:
    if len(poly)<3:break
    poly=clip(poly,ax,value,g)
   if len(poly)<3:continue
   area=abs(np.sum(poly[:,0]*np.roll(poly[:,1],-1)-poly[:,1]*np.roll(poly[:,0],-1)))/2
   if area>1e-6:ids.append(i)
  if ids:rows.append(dict(mesh=mesh,primitive=pi,material=p['material'],material_name=d['materials'][p['material']]['name'],intersecting_triangles=len(ids),triangle_ids=ids))
report=dict(status='PROPOSED_BOUNDED_SCOPE_NOT_GEOMETRY_APPROVAL',parent_sha256=sha(source),source_native_support='Lower cluster original art [502,21,514,28], adjacent upper tip extends to approximately y14; provisional attachment near [498.5,21] remains inferred.',proposed_art_bbox=box,box_semantics='Neighborhood selection for source/receiver repair only. Not a new alpha/acceptance mask, silhouette or broad physical plate. Split at the boundary and preserve original outside pieces exactly.',candidate_triangle_intersections=rows,collision_provenance='All20 prototype collisions are10 observed-crown front triangles and their inferred back pairs. No independent wood mesh occurs among those collisions.',preservation=['Independent native14RGBA/ownership fixed comparison remains authoritative.','Original observed material texels/UV correspondence and unaffected geometry retained.','New physical depth/topology explicitly subject to new approval; olddepth comparison remains diagnostic.','Never treat all source-mask foliage as one component.'])
(OUT/'receiver-repair-scope.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps([(x['mesh'],x['primitive'],x['intersecting_triangles'],x['material_name'])for x in rows]))

"""Test a minimal inferred foot inset while preserving accepted native source rays."""
from pathlib import Path
import os,json,hashlib,math,sys
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'bounded-lower-wall-oct20-v1';I=L/'eave-continuation-oct19-retry-v1/candidate.blend';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert h(I)=='3d8d4b8c3f227d0b958664ca2a11fe46fed8364fd9c7d64ba8199a0563ba0808'
sys.path.insert(0,str(R/'level-editor/refinement/blender'));from physical_opacity import OpacityRegistry
bpy.ops.wm.open_mainfile(filepath=str(I));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();target=next(o for o in bpy.data.collections['york Working'].all_objects if o.get('source_node')=='building-634');old=[v.co.copy()for v in target.data.vertices];bottom=[]
for p in target.data.polygons:
 a,b,c=[target.matrix_world@target.data.vertices[i].co for i in list(p.vertices)[:3]]
 if (b-a).cross(c-a).normalized().z<-.8:bottom.extend(p.vertices)
bottom=sorted(set(bottom));assert len(bottom)>=4;center=sum((target.matrix_world@old[i]for i in bottom),Vector())/len(bottom)
support=[t for r in json.loads((L/'contact-context-recovered-oct19-v3/geometry.json').read_text())['rows']if r['source']=='building-086'for t in r['triangles']]
def z_at(p):
 zs=[]
 for tri in support:
  a,b,c=map(Vector,tri);u=b-a;v=c-a;det=u.x*v.y-u.y*v.x
  if abs(det)<1e-9:continue
  d=p-a;x=(d.x*v.y-d.y*v.x)/det;y=(u.x*d.y-u.y*d.x)/det
  if x>=-1e-5 and y>=-1e-5 and x+y<=1.00001:zs.append(a.z+x*u.z+y*v.z)
 assert zs;return min(zs,key=lambda z:abs(z-p.z))
def tree():
 verts=[];tris=[];owners=[];opacity=OpacityRegistry()
 for o in bpy.data.collections['york Working'].all_objects:
  if o.type!='MESH' or o.hide_render:continue
  mesh=o.data;offset=len(verts);verts.extend(o.matrix_world@v.co for v in mesh.vertices);mesh.calc_loop_triangles()
  for t in mesh.loop_triangles:tris.append([offset+i for i in t.vertices]);owners.append(o.get('source_node'));opacity.add(o,mesh,t)
 return opacity.wrap(BVHTree.FromPolygons(verts,tris,all_triangles=True)),owners
angle=math.radians(35);toward=Vector((0,-math.cos(angle),math.sin(angle)));down=Vector((0,-math.sin(angle),-math.cos(angle)))
M=R/'level-editor/work/active/york/baseline/masks';mask=json.loads((M/'manifest.json').read_text())['masks'][465];image=bpy.data.images.load(str(M/mask['png']));pixels=list(image.pixels);w,hh=image.size
covered=lambda x,y:0<=x-mask['box_top_left'][0]<w and 0<=y-mask['box_top_left'][1]<hh and pixels[((hh-1-(y-mask['box_top_left'][1]))*w+x-mask['box_top_left'][0])*4]>.5
points=[(x,y)for y in range(429,793)for x in range(374,584)]
def rays():
 t,owners=tree();rows={}
 for x,y in points:
  origin=Vector((x+.5,0,0))+down*(y+.5)+toward*100000;hit=t.ray_cast(origin,-toward)
  rows[x,y]=(owners[hit[2]],hit[0].copy())if hit[2]is not None else(None,None)
 return rows
baseline=rays();trials=[];accepted=None
known_z=[pos.z for xy,(owner,pos)in baseline.items()if owner=='building-634'and covered(*xy)];assert known_z
cutz=min(known_z)-1
bm=bmesh.new();bm.from_mesh(target.data);plane_co=target.matrix_world.inverted()@Vector((0,0,cutz));plane_no=target.matrix_world.to_3x3().transposed()@Vector((0,0,1));bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=1e-7,plane_co=plane_co,plane_no=plane_no,clear_inner=False,clear_outer=False);bm.to_mesh(target.data);bm.free();target.data.update();old=[v.co.copy()for v in target.data.vertices];bottom=[]
for p in target.data.polygons:
 a,b,c=[target.matrix_world@old[i]for i in list(p.vertices)[:3]]
 if (b-a).cross(c-a).normalized().z<-.8:bottom.extend(p.vertices)
bottom=sorted(set(bottom));affected=[i for i,p in enumerate(old)if(target.matrix_world@p).z<cutz-1e-5]
assert affected and cutz>max((target.matrix_world@old[i]).z for i in bottom)+5

for amount in [.25,.5,1,2,3,5]:
 for i in affected:
  p=target.matrix_world@old[i];v=center-p;v.z=0;v.normalize();p+=v*amount*min(1,(cutz-p.z)/10)
  if i in bottom:p.z=z_at(p)
  target.data.vertices[i].co=target.matrix_world.inverted()@p
 target.data.update();bpy.context.view_layer.update();current=rays();changed_known=[];new_unowned=[];removed=[]
 for xy,(owner,pos) in baseline.items():
  new,np=current[xy]
  if owner=='building-634'and covered(*xy)and(new!=owner or(pos-np).length>.001):changed_known.append(list(xy))
  if new=='building-634'and owner!=new and not covered(*xy):new_unowned.append(list(xy))
  if owner=='building-634'and new!=owner:removed.append(list(xy))
 cleared=all(current[tuple(xy)][0]!='building-634'for xy in [[580,699],[577,703]])
 trial={'bounded_lower_wall_inset':amount,'changed_known':changed_known,'new_unowned':new_unowned,'removed':removed,'two_original_unowned_pixels_cleared':cleared};trials.append(trial)
 if not changed_known and not new_unowned and cleared:accepted=amount;break
report={'status':'CANDIDATE_REQUIRES_CONTACT_AND_VISUAL_REVIEW'if accepted else'HOLD_NO_PASSING_SMALL_INSET','input_sha256':h(I),'trials':trials,'canonical_writes':False}
if accepted is not None:
 bm=bmesh.new();bm.from_mesh(target.data);assert all(e.is_manifold for e in bm.edges);assert bm.calc_volume(signed=True)>0;bm.free();bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'));report['model_sha256']=h(O/'candidate.blend');report['cut_z']=cutz;report['minimum_observed_z']=min(known_z);report['changed_vertex_ids']=affected
(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='trials'}))

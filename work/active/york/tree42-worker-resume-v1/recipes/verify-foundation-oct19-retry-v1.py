"""Independently reopen baseline and candidate; compare retained surfaces and contact."""
from pathlib import Path
import os,sys,json,hashlib,math
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'foundation-verification-oct19-retry-v1';I=L/'foundation-continuation-oct19-v1';B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1/two-houses-closed-v101/scene.blend';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();construction=json.loads((I/'construction.json').read_text());assert h(I/'candidate.blend')==construction['model_sha256'];targets={r['source']:r for r in construction['rows']};angle=math.radians(35);toward=Vector((0,-math.cos(angle),math.sin(angle)));down=Vector((0,-math.sin(angle),-math.cos(angle)))
def read(p):
 bpy.ops.wm.open_mainfile(filepath=str(p));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();rows={};verts=[];tris=[];owners=[]
 for ob in bpy.data.collections['york Working'].all_objects:
  if ob.type!='MESH' or ob.hide_render:continue
  mesh=ob.data;v=[ob.matrix_world@x.co for x in mesh.vertices];faces=[]
  for face in mesh.polygons:
   faces.append({'vertices':[list(v[i])for i in face.vertices],'uv':{uv.name:[list(uv.data[i].uv)for i in face.loop_indices]for uv in mesh.uv_layers},'material':mesh.materials[face.material_index].name if mesh.materials else None})
  source=ob.get('source_node');rows[ob.name]={'source':source,'faces':faces};offset=len(verts);verts.extend(v);mesh.calc_loop_triangles()
  for t in mesh.loop_triangles:tris.append([offset+i for i in t.vertices]);owners.append((source,t.polygon_index,ob.name))
 return rows,BVHTree.FromPolygons(verts,tris,all_triangles=True),owners
base,bt,bo=read(B);modified,mt,mo=read(I/'candidate.blend');assert set(base)==set(modified);results=[];targetpoints=[]
for name,row in base.items():
 changed=modified[name];source=row['source']
 if source not in targets:assert row==changed,name;continue
 original=[]
 for f in row['faces']:
  a,b,c=map(Vector,f['vertices'][:3]);n=(b-a).cross(c-a).normalized()
  if n.z>=-.8:original.append(f)
 assert changed['faces'][:len(original)]==original,(name,'retained upper faces or UV/material changed')
 for f in changed['faces']:targetpoints.extend(f['vertices'])
 results.append({'source':source,'upper_faces_exact':len(original),'added_faces':len(changed['faces'])-len(original)})
project=lambda p:(p[0],Vector(p).dot(down));xy=[project(p)for p in targetpoints];box=[math.floor(min(p[i]for p in xy))-1 for i in [0,1]]+[math.ceil(max(p[i]for p in xy))+1 for i in [0,1]];new_visible=[];changed_original=[]
for y in range(box[1],box[3]):
 for x in range(box[0],box[2]):
  origin=Vector((x+.5,0,0))+down*(y+.5)+toward*100000
  a=bt.ray_cast(origin,-toward);b=mt.ray_cast(origin,-toward);old=bo[a[2]] if a[2]is not None else None;new=mo[b[2]]if b[2]is not None else None
  if old and old[0]in targets and (not new or new[0]!=old[0]or(a[0]-b[0]).length>.001):changed_original.append([x,y,old,new])
  if new and new[0]in targets and (not old or old[0]!=new[0]):new_visible.append([x,y,old,new])
status='PASS_RETAINED_UPPER_SURFACES_AND_OPAQUE_SOURCE_RAYS'if not changed_original and not new_visible else'HOLD_SOURCE_RAY_CHANGES_REQUIRE_ARTWORK_REVIEW'
report={'status':status,'baseline_sha256':h(B),'model_sha256':h(I/'candidate.blend'),'unchanged_other_meshes':len(base)-5,'rows':results,'source_domain':box,'previous_target_pixels_changed':len(changed_original),'new_target_pixels':len(new_visible),'changed_original':changed_original,'new_visible':new_visible,'limitations':['Whole saved opaque mesh rays are diagnostic; native masks and alpha-aware foliage still require source-projection bake review.','Eave correction remains unresolved.'],'canonical_writes':False};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k not in ['changed_original','new_visible','rows','limitations']}))

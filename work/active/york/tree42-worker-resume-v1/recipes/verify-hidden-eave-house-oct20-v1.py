"""Independent saved eave readback: preserved slopes, closed volumes and actual base support."""
from pathlib import Path
import os,json,hashlib,collections
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,bmesh
from mathutils import Vector
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';I=L/'hidden-eave-bounded-foot-oct20-v1';O=L/'hidden-eave-house-verification-oct20-v1';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
construction=json.loads((I/'report.json').read_text());assert h(I/'candidate.blend')==construction['model_sha256'];targets={'building-633','building-634','building-638','building-648','building-649'}
support=[t for r in json.loads((L/'contact-context-recovered-oct19-v3/geometry.json').read_text())['rows']if r['source']=='building-086'for t in r['triangles']]
def height(p,t):
 a,b,c=map(Vector,t);u=b-a;v=c-a;det=u.x*v.y-u.y*v.x
 if abs(det)<1e-9:return None
 d=p-a;x=(d.x*v.y-d.y*v.x)/det;y=(u.x*d.y-u.y*d.x)/det
 return a.z+x*u.z+y*v.z if x>=-1e-5 and y>=-1e-5 and x+y<=1.00001 else None
def read(path):
 bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();result={}
 for o in bpy.data.collections['york Working'].all_objects:
  if o.type!='MESH':continue
  vertices=[o.matrix_world@v.co for v in o.data.vertices];faces=[]
  for p in o.data.polygons:
   v=[vertices[i]for i in p.vertices];n=sum((v[i].cross(v[(i+1)%len(v)])for i in range(len(v))),Vector()).normalized();faces.append({'v':[list(x)for x in v],'normal_z':n.z,'uv':{u.name:[list(u.data[i].uv)for i in p.loop_indices]for u in o.data.uv_layers},'material':o.data.materials[p.material_index].name})
  result[o.name]={'source':o.get('source_node'),'faces':faces}
 return result
base=read(L/'foundation-continuation-oct19-v1/candidate.blend');current=read(I/'candidate.blend');assert base.keys()==current.keys();rows=[]
for name,row in current.items():
 original=base[name];source=row['source']
 if source not in targets-{'building-638'}:assert row==original,(name,'outside-eave geometry modified')
 else:
  roof=[p for p in original['faces']if p['normal_z']>.15];assert row['faces'][:len(roof)]==roof,(name,'roof geometry/material/UV changed')
 if source not in targets:continue
 bottom=[p for p in row['faces']if p['normal_z']<-.8];samples=[]
 for p in bottom:
  vertices=[Vector(v)for v in p['v']];points=vertices+[sum(vertices,Vector())/len(vertices)]
  for point in points:
   heights=[z for t in support if(z:=height(point,t))is not None];assert heights,(source,'uncovered bottom');gap=min(abs(point.z-z)for z in heights);samples.append(gap)
 assert max(samples)<.02,(source,'saved bottom contact gap',max(samples));obj=bpy.data.objects[name];bm=bmesh.new();bm.from_mesh(obj.data);assert all(e.is_manifold for e in bm.edges);volume=bm.calc_volume(signed=True);assert volume>0;bm.free();rows.append({'source':source,'bottom_samples':len(samples),'max_support_gap':max(samples),'closed_positive_volume':volume})
assert len(rows)==5
(O/'report.json').write_text(json.dumps({'status':'PASS_SAVED_ROOFS_AND_SUPPORT_CONTACT','candidate_sha256':h(I/'candidate.blend'),'rows':rows,'outside_meshes_unchanged':len(current)-4,'limits':['Source pixel and appearance review still required.'],'canonical_writes':False},indent=2)+'\n')

import math
angle=math.radians(35)
points=[(x,y)for y in range(429,793)for x in range(374,584)]
def rays():
 import numpy as np
 H,W=364,210;depth=np.full((H,W),-np.inf);owner=np.empty((H,W),dtype=object);owner[:]=None;down64=np.array([0,-math.sin(angle),-math.cos(angle)]);toward64=np.array([0,-math.cos(angle),math.sin(angle)])
 for ob in bpy.data.collections['york Working'].all_objects:
  if ob.type!='MESH' or ob.hide_render:continue
  mesh=ob.data;assert not any(m and m.get('foliage_physical_opacity')for m in mesh.materials),'Alpha coverage requires explicit raster support'
  vs=np.array([list(ob.matrix_world@v.co)for v in mesh.vertices]);mesh.calc_loop_triangles()
  for t in mesh.loop_triangles:
   v3=vs[list(t.vertices)];p=np.stack([v3[:,0],v3@down64],axis=1);aa=p[0];u=p[1]-aa;v=p[2]-aa;den=u[0]*v[1]-u[1]*v[0]
   if abs(den)<1e-12:continue
   x0=max(374,int(math.ceil(float(p[:,0].min())-.5)));x1=min(584,int(math.floor(float(p[:,0].max())-.5))+1);y0=max(429,int(math.ceil(float(p[:,1].min())-.5)));y1=min(793,int(math.floor(float(p[:,1].max())-.5))+1)
   if x0>=x1 or y0>=y1:continue
   yy,xx=np.mgrid[y0:y1,x0:x1];qx=xx+.5-aa[0];qy=yy+.5-aa[1];bb=(qx*v[1]-qy*v[0])/den;cc=(u[0]*qy-u[1]*qx)/den;dd=v3@toward64;zz=dd[0]+bb*(dd[1]-dd[0])+cc*(dd[2]-dd[0]);view=depth[y0-429:y1-429,x0-374:x1-374];inside=(bb>=0)&(cc>=0)&(bb+cc<=1)&(zz>view);view[inside]=zz[inside];owner[y0-429:y1-429,x0-374:x1-374][inside]=ob.get('source_node')
 rows={}
 for x,y in points:
  z=depth[y-429,x-374];who=owner[y-429,x-374];pos=np.array([x+.5,0,0])+down64*(y+.5)+toward64*z if np.isfinite(z)else None;rows[x,y]=(who,Vector(pos)if pos is not None else None)
 return rows

B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1/two-houses-closed-v101/scene.blend'
assert h(B)=='e0bf82428c7954b2a191ef5ceece70b7a9f3efc6ff6697f32e327b45e62b1e83'
bpy.ops.wm.open_mainfile(filepath=str(B));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();original_rays=rays()
bpy.ops.wm.open_mainfile(filepath=str(I/'candidate.blend'));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();candidate_rays=rays();changed=[];added=[]
for xy,(owner,position)in original_rays.items():
 new,location=candidate_rays[xy]
 if owner in targets and(new!=owner or(location-position).length>.001):changed.append(list(xy))
 if new in targets and owner not in targets:added.append(list(xy))
report={'status':'PASS_ALL_FIVE_SOURCE_DOMAINS'if not changed and not added else'HOLD_SOURCE_DIFFERENCES','baseline_sha256':h(B),'model_sha256':h(I/'candidate.blend'),'domain':[374,429,584,793],'original_target_pixels_changed':changed,'new_target_pixels':added,'method':'Float64 barycentric raster over exact world-space saved triangles; all five target owners, no mask expansion.'}
(O/'source-report.json').write_text(json.dumps(report,indent=2)+'\n');assert not changed and not added,report['status'];print(report['status'])

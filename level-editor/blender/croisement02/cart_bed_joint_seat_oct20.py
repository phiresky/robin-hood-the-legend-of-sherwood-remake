"""Seat rigid wreck fragments along source rays without changing their projection."""
import argparse,json,math,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'bed-joint-seated-v1';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10 GiB free required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'gear-contact-input-v1/candidate.blend'));bpy.context.scene.frame_set(100);bpy.context.view_layer.update();gear_names=json.loads((B/'gear-contact-input-v1/body-gear-contact-handoff-v1.json').read_text())['objects'];gear_trees=[BVHTree.FromPolygons([bpy.data.objects[n].matrix_world@v.co for v in bpy.data.objects[n].data.vertices],[list(f.vertices)for f in bpy.data.objects[n].data.polygons])for n in gear_names];bpy.ops.wm.open_mainfile(filepath=str(B/'bearing-joint-contact-v2/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();pieces=[o for o in scene.objects if o.type=='MESH'and (o.name.startswith('Retained bed')or o.name.startswith('Forward ')or o.name.startswith('Inferred axle bearing'))];s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=np.array([0,-c,s]);proj=np.array([[1,0,0],[0,-s,-c]])
 base={o.name:np.array([list(o.matrix_world@v.co)for v in o.data.vertices])for o in pieces};mats={o.name:o.matrix_world.copy()for o in pieces}
 def box(ob,vertices):
  normals=[];normal_matrix=np.linalg.inv(np.array(ob.matrix_world)[:3,:3]).T
  for face in sorted(ob.data.polygons,key=lambda f:f.area,reverse=True):
   n=normal_matrix@np.array(face.normal);length=np.linalg.norm(n)
   if length<1e-10:continue
   n/=length
   if all(abs(n@old)<.99 for old in normals):normals.append(n)
   if len(normals)==2:break
  if len(normals)!=2:raise RuntimeError('No rectangular fragment axes '+ob.name)
  x=normals[0];y=normals[1]-x*(normals[1]@x);y/=np.linalg.norm(y);axes=np.array([x,y,np.cross(x,y)]);center=vertices.mean(0);p=(vertices-center)@axes.T;low=p.min(0);high=p.max(0);return center+((low+high)/2)@axes,axes,(high-low)/2
 boxes={o.name:box(o,base[o.name])for o in pieces}
 def penetrates(a,b):
  ca,aa,ea=a;cb,ab,eb=b;axes=list(aa)+list(ab)+[np.cross(x,y)for x in aa for y in ab];d=cb-ca
  for axis in axes:
   length=np.linalg.norm(axis)
   if length<1e-8:continue
   axis=axis/length;overlap=np.sum(ea*np.abs(aa@axis))+np.sum(eb*np.abs(ab@axis))-abs(d@axis)
   if overlap<=.002:return False
  return True
 # Exact canonical stump triangles, with the existing embedded map wrapper applied by importer.
 before=set(scene.objects);path=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/root-stump-transfer-oct20-v1/model.glb';bpy.ops.import_scene.gltf(filepath=str(path));context=[o for o in scene.objects if o not in before]
 for o in context:
  if o.parent not in context:o.location+=Vector((1326,-643,0))
 bpy.context.view_layer.update();stumps=[BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])for o in context if o.type=='MESH'];stumps+=gear_trees;polys={o.name:[list(f.vertices)for f in o.data.polygons]for o in pieces}
 fixed=[];rows=[]
 # Keep the contiguous bed together, then seat support beams and disconnected wood.
 group=[o for o in pieces if (o.name.startswith('Retained bed')and not o.name.endswith('piece 1'))or o.name.startswith('Inferred axle bearing')]
 def stump_clear(name,t):
  vertices=base[name]+ray*t;tree=BVHTree.FromPolygons([Vector(v)for v in vertices],polys[name]);return all(not tree.overlap(st)for st in stumps)
 tgroup=None
 for t in sorted(np.arange(-32,81,.1),key=abs):
  if all((base[o.name][:,2]+s*t).min()>=.0001 and stump_clear(o.name,t)for o in group):tgroup=float(t);break
 if tgroup is None:raise RuntimeError('No combined bed/bearing clearance against stump and actual gear within source-ray search range')
 def install(o,t,role):
  matrix=mats[o.name].copy();matrix.translation+=Vector(ray*t);o.matrix_world=matrix;o.keyframe_insert('location',frame=100);o.keyframe_insert('rotation_euler',frame=100);ca,ax,ex=boxes[o.name];fixed.append((o.name,(ca+ray*t,ax,ex)));rows.append({'name':o.name,'source_ray_depth_shift':t,'minimum_z':float((base[o.name][:,2]+s*t).min()),'source_projection_max_error':float(np.max(np.abs((base[o.name]+ray*t)@proj.T-base[o.name]@proj.T))),'role':role})
 for o in group:install(o,tgroup,'retained connected bed; source depth inferred from stump clearance')
 loose=[o for o in pieces if o not in group];loose.sort(key=lambda o:(0 if 'bearer'in o.name else 1,base[o.name][:,2].mean(),o.name))
 for o in loose:
  name=o.name;ca,ax,ex=boxes[name];floor=(.0001-base[name][:,2].min())/s
  def clear(t):return not any(penetrates((ca+ray*t,ax,ex),bb)for _,bb in fixed)and stump_clear(name,t)
  chosen=None
  for t in np.arange(floor,floor+120,.25):
   if clear(float(t)):
    low=max(floor,t-.25);high=t
    for _ in range(12):
     mid=(low+high)/2
     if clear(mid):high=mid
     else:low=mid
    chosen=float(high);break
  if chosen is None:raise RuntimeError('No collision-free seat '+name)
  install(o,chosen,'source-ray depth inferred from first clear ground/support seat')
 bpy.context.view_layer.update();crossings=[]
 for i,(name,bb)in enumerate(fixed):
  for other,cc in fixed[i+1:]:
   if penetrates(bb,cc):crossings.append([name,other])
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 scene.render.resolution_x=scene.render.resolution_y=600;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=220;target=Vector((1300,-590,20))
 for name,rv in [('native',Vector(ray)),('overhead',Vector((0,-.01,1))),('reverse',Vector((0,c,s)))]:
  scene.camera.location=target+rv*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'{name}.png');bpy.ops.render.render(write_still=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_TERMINAL_DEPTH_SEATING_REQUIRES_SOURCE_AND_CONTACT_REVIEW','bed_group_depth_shift':tgroup,'actual_gear_obstacles':gear_names,'rows':rows,'obb_penetrations':crossings,'limits':['Face-normal orthogonal boxes bound these rectangular fragments; independent containment audit remains required.','Stump crossing uses triangle intersections; containment needs independent verification.','Source projection preserved, but original terminal shape already a new private hypothesis.','No complete66..99 motion or canopy/body wall completion claim.']},indent=2)+'\n')
finally:release()

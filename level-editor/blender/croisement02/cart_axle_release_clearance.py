"""Find small private axle translations clearing wheel rims and outer spokes."""
import argparse,json,sys,math,itertools
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-release-clearance-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v3/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());names=[d['parts']['Front axle / far remaining segment'],d['parts']['Axle 76']];poses={};s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));shifts=[Vector((0,0,0))]
 for radius in [.5,1,2,3,4,6,8,12,16,24,32,48]:
  shifts.extend([ray*radius,ray*(-radius)])
  shifts.extend([Vector(v).normalized()*radius for v in itertools.product([-1,0,1],repeat=3)if any(v)])
 shifts.sort(key=lambda v: v.length+8*(v.x*v.x+(-v.y*s-v.z*c)**2)**.5);rows=[]
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={n:scene.objects[n].matrix_world.copy()for n in names};wv=[];wf=[]
  for axle,side in itertools.product([0,76],[-1,1]):
   rim=scene.objects[f'Wheel rim {axle} {side}'];rv=np.array([list(rim.matrix_world@v.co)for v in rim.data.vertices]);center=Vector((rv.min(0)+rv.max(0))/2)
   for label in ['rim','hub and spokes']:
    obj=scene.objects[f'Wheel {label} {axle} {side}'];points=[obj.matrix_world@v.co for v in obj.data.vertices];off=len(wv);wv.extend(points)
    for face in obj.data.polygons:
     if label=='rim'or any((points[i]-center).length>6 for i in face.vertices):wf.append([off+i for i in face.vertices])
  forbidden=BVHTree.FromPolygons(wv,wf)
  for name in names:
   obj=scene.objects[name];points=[obj.matrix_world@v.co for v in obj.data.vertices];faces=[list(f.vertices)for f in obj.data.polygons];chosen=None;before=len(BVHTree.FromPolygons(points,faces).overlap(forbidden))
   for shift in shifts:
    if min(p.z+shift.z for p in points)<-.001:continue
    count=len(BVHTree.FromPolygons([p+shift for p in points],faces).overlap(forbidden))
    if not count:chosen=shift;break
   rows.append({'tick':tick,'part':name,'before_outer_wheel_intersections':before,'translation':list(chosen)if chosen is not None else None,'source_pixel_shift':(chosen.x**2+(-chosen.y*s-chosen.z*c)**2)**.5 if chosen is not None else None})
   if chosen is not None:poses[tick][name]=Matrix.Translation(chosen)@poses[tick][name]
 for tick,parts in poses.items():
  for name,mat in parts.items():obj=scene.objects[name];obj.matrix_world=mat;obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'status':'PRIVATE_DISCRETE_CLEARANCE_SEARCH','records':rows,'limits':['Only outer wheel surfaces checked; hub sphere radius6 permits intended axle contact.','Independent perframe translation is diagnostic; continuity, sourcevisibility, body/stump/axle collisions pending.','No geometry deletion or scaling. Existing frontwheel-stump issue remains in this baseline.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print([r for r in rows if r['before_outer_wheel_intersections']or r['translation']is None])
finally:release()

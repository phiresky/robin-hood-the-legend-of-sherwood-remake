"""Find small private axle translations clearing wheel rims and outer spokes."""
import argparse,json,sys,math,itertools
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-release-smooth-clearance-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v3/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());names=[d['parts']['Front axle / far remaining segment'],d['parts']['Axle 76']];poses={};cache={};s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));shifts=[Vector((0,0,0))]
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
  cache[tick]={'forbidden':forbidden,'parts':{name:([scene.objects[name].matrix_world@v.co for v in scene.objects[name].data.vertices],[list(f.vertices)for f in scene.objects[name].data.polygons])for name in names}}
 def pulse(tick,start,end):return math.sin(math.pi*(tick-start)/(end-start))**2 if start<tick<end else 0
 for name in names:
  found=None
  choices=sorted(itertools.product([0,8,12,16,24,32,48,64],[0,8,12,16,24,32,48,64]),key=lambda pair:sum(pair))
  for early,late in choices:
   good=True
   for tick,row in cache.items():
    amount=early*pulse(tick,60,65)+late*pulse(tick,65,82);points,faces=row['parts'][name];shift=ray*amount
    if BVHTree.FromPolygons([p+shift for p in points],faces).overlap(row['forbidden']):good=False;break
   if good:found=(early,late);break
  if found is None:raise RuntimeError(f'No smooth positive depth candidate for {name}')
  for tick,row in cache.items():
   amount=found[0]*pulse(tick,60,65)+found[1]*pulse(tick,65,82);shift=ray*amount;poses[tick][name]=Matrix.Translation(shift)@poses[tick][name];rows.append({'tick':tick,'part':name,'camera_depth_shift':amount,'world_translation':list(shift),'early_amplitude':found[0],'late_amplitude':found[1]})
 for tick,parts in poses.items():
  for name,mat in parts.items():obj=scene.objects[name];obj.matrix_world=mat;obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'status':'PRIVATE_SMOOTH_CAMERA_DEPTH_CLEARANCE','records':rows,'limits':['Only outer wheel surfaces checked; hub sphere radius6 permits intended axle contact.','Two smooth squared-sine depth pulses; native projection unchanged. Body/stump/axle collisions and actual source visibility pending.','No geometry deletion or scaling. Existing frontwheel-stump issue remains in this baseline.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({name:[r['early_amplitude'],r['late_amplitude']]for name in names for r in rows if r['part']==name})
finally:release()

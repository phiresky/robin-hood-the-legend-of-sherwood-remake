"""Find small private axle translations clearing wheel rims and outer spokes."""
import argparse,json,sys,math,itertools
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-release-path-search-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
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
 screen_y=Vector((0,-s,-c));offsets=[ray*depth+Vector((dx,0,0))+screen_y*dy for depth in range(-32,65,4)for dx,dy in [(0,0),(-2,0),(2,0),(0,-2),(0,2),(-1,-1),(-1,1),(1,-1),(1,1)]];offsets.sort(key=lambda v:v.length);path_reports={}
 for name in names:
  layers=[];costs=[];parents=[]
  for tick,row in cache.items():
   points,faces=row['parts'][name];valid=[]
   options=[Vector()]if tick==60 or tick>=86 else offsets
   for shift in options:
    if min(p.z+shift.z for p in points)<-.001:continue
    if not BVHTree.FromPolygons([p+shift for p in points],faces).overlap(row['forbidden']):valid.append(shift)
   if not valid:raise RuntimeError(f'No candidates {name} tick{tick}')
   own=np.array([.01*v.length_squared+5*(v.x*v.x+(-v.y*s-v.z*c)**2)for v in valid]);vectors=np.array([list(v)for v in valid]);layers.append(valid)
   if not costs:costs.append(own);parents.append(None)
   else:
    prev=np.array([list(v)for v in layers[-2]]);transition=((prev[:,None,:]-vectors[None,:,:])**2).sum(2)*.25+costs[-1][:,None];best=transition.argmin(0);costs.append(own+transition[best,np.arange(len(valid))]);parents.append(best)
  idx=int(costs[-1].argmin());selected=[]
  for i in range(len(layers)-1,-1,-1):
   selected.append(layers[i][idx])
   if i:idx=int(parents[i][idx])
  selected.reverse();path_reports[name]={'total_cost':float(costs[-1].min()),'maximum_step_world':max((a-b).length for a,b in zip(selected,selected[1:]))}
  for tick,shift in zip(cache,selected):poses[tick][name]=Matrix.Translation(shift)@poses[tick][name];rows.append({'tick':tick,'part':name,'world_translation':list(shift),'native_pixel_shift':[shift.x,-shift.y*s-shift.z*c]})
 for tick,parts in poses.items():
  for name,mat in parts.items():obj=scene.objects[name];obj.matrix_world=mat;obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'status':'PRIVATE_MINIMUM_COST_RELEASE_CLEARANCE','records':rows,'paths':path_reports,'limits':['Only outer wheel surfaces checked; hub sphere radius6 permits intended axle contact.','Discrete path penalizes translation and step changes; source shift capped by candidate grid~2pixels. Actual source visibility, interpolation, body/stump/axle collisions pending.','No geometry deletion or scaling. Existing frontwheel-stump issue remains in this baseline.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(path_reports)
finally:release()

"""Compare the two source-equivalent depth branches with grounded current-stump context."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-endpoint-grounded-planar-search-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-assembly-stump-clearance-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();d=json.loads((B/'axle-motion-v3/report.json').read_text());names=['Wheel rim 0 1','Wheel hub and spokes 0 1',d['parts']['Front axle / near retained segment']];s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));stub=bpy.data.objects[names[-1]];stumps=[o for o in scene.objects if o.type=='MESH'and 'Logging Clearing Stumps'in o.name]
 def tree(objs):
  v=[];f=[]
  for o in objs:
   off=len(v);v.extend([o.matrix_world@x.co for x in o.data.vertices]);f.extend([[off+i for i in q.vertices]for q in o.data.polygons])
  return BVHTree.FromPolygons(v,f)
 fixed=tree(stumps);bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v3/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();base={n:scene.objects[n].matrix_world.copy()for n in names};allpts=[base[n]@v.co for n in names for v in scene.objects[n].data.vertices];pivot=sum(allpts,Vector())/len(allpts);reflection=np.eye(3)-2*np.outer(np.array(ray),np.array(ray));rows=[]
 candidates=[]
 for dx in np.arange(-8,8.001,.25):
  for dy in np.arange(-8,8.001,.25):candidates.append((float((dx*dx+(dy*s)**2)**.5),Vector((float(dx),float(dy),0))))
 candidates.sort(key=lambda item:item[0]);chosen=None
 for pixelcost,shift in candidates:
  for n in names:scene.objects[n].animation_data_clear();scene.objects[n].matrix_world=Matrix.Translation(shift)@base[n]
  bpy.context.view_layer.update();pairs={n:len(tree([scene.objects[n]]).overlap(fixed))for n in names}
  if not any(pairs.values()):chosen={'world_shift':list(shift),'native_pixel_shift':[shift.x,-shift.y*s],'native_pixel_shift_length':pixelcost,'stump_intersections':pairs};break
 if chosen is None:raise RuntimeError('No grounded planar solution within8units')
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);rows=[chosen]
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_MINIMUM_PLANAR_SOURCE_DEVIATION','branches':rows,'limits':['Rigid grounded translation changes source projection by reported amount; NOT approved or source-qualified.','Actual contact/texture appearance and physical stability remain to review.']},indent=2)+'\n');print(json.dumps(rows))
finally:release()

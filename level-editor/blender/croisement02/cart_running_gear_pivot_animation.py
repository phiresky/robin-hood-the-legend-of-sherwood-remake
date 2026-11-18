"""Animate retained geometry about local physical centers without changing keyed world poses."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'running-gear-centered-pivots-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector,Matrix
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-global-plane-running-gear-v1/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());groups={f'Wheel pivot {axle} {side}':[f'Wheel {part} {axle} {side}'for part in['rim','hub and spokes']]for axle in[0,76]for side in[-1,1]};groups.update({name+' pivot':[obj]for name,obj in d['parts'].items()});poses={}
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={n:scene.objects[n].matrix_world.copy()for names in groups.values()for n in names}
 pivots={};centers={}
 for name,names in groups.items():
  obj=scene.objects[names[0]];center=Vector(tuple((min(v.co[i]for v in obj.data.vertices)+max(v.co[i]for v in obj.data.vertices))/2 for i in range(3)));centers[name]=center
  for parts in poses.values():
   reference=parts[names[0]]
   for child in names:assert max(abs(reference[r][c]-parts[child][r][c])for r in range(4)for c in range(4))<.001
  pivot=bpy.data.objects.new(name,None);scene.collection.objects.link(pivot);pivot.rotation_mode='QUATERNION';pivots[name]=pivot
  for child in names:
   obj=scene.objects[child];obj.animation_data_clear();obj.parent=pivot;obj.matrix_parent_inverse=Matrix.Identity(4);obj.matrix_basis=Matrix.Translation(-center)
 previous={}
 for tick,parts in poses.items():
  for name,names in groups.items():
   pivot=pivots[name];mat=parts[names[0]]@Matrix.Translation(centers[name]);loc,q,scale=mat.decompose()
   if name in previous and q.dot(previous[name])<0:q.negate()
   previous[name]=q.copy();pivot.location=loc;pivot.rotation_quaternion=q;pivot.scale=scale;pivot.keyframe_insert('location',frame=tick+1);pivot.keyframe_insert('rotation_quaternion',frame=tick+1);pivot.keyframe_insert('scale',frame=tick+1)
 for pivot in pivots.values():
  for layer in pivot.animation_data.action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 error=0
 for tick,parts in poses.items():
  scene.frame_set(tick+1);bpy.context.view_layer.update()
  for name,mat in parts.items():error=max(error,max(abs(scene.objects[name].matrix_world[r][c]-mat[r][c])for r in range(4)for c in range(4)))
 assert error<.001,error
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'maximum_integer_matrix_error':error,'pivots':{k:list(v)for k,v in centers.items()},'limits':['Geometry and integer poses retained; interpolation now uses physical centers. Subframe contacts and source appearance require independent audit.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report)
finally:release()

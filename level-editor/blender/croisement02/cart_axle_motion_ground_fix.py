"""Ground the attached front-wheel and axle assembly without changing native projection."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-motion-v3';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v1/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v1/report.json').read_text());names=['Wheel rim 0 1','Wheel hub and spokes 0 1',d['parts']['Front axle / near retained segment']];poses={};local={n:[v.co.copy()for v in scene.objects[n].data.vertices]for n in names};s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));rows=[]
 for tick in range(60,100):scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={n:scene.objects[n].matrix_world.copy()for n in names}
 for tick in range(60,100):
  minimum=min((poses[tick][n]@v).z for n in names for v in local[n]);lift=max(0,-minimum+.0001)if minimum<-.001 else 0;shift=ray*(lift/s);maxpixel=0
  for name in names:
   obj=scene.objects[name];obj.matrix_world=Matrix.Translation(shift)@poses[tick][name];obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1);maxpixel=max(maxpixel,abs(shift.x),abs(-shift.y*s-shift.z*c))
  rows.append({'tick':tick,'ground_minimum_before':minimum,'assembly_vertical_lift':lift,'native_projection_delta':maxpixel})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);d['status']='PRIVATE_AXLE_ASSEMBLY_GROUND_CORRECTED';d['front_assembly_ground_fix']=rows;d['limits'].append('Joint depth lift at80/81 preserves native projection; stump/body and continuous collisions pending.');(O/'report.json').write_text(json.dumps(d,indent=2)+'\n');print([(r['tick'],r['assembly_vertical_lift'])for r in rows if r['assembly_vertical_lift']])
finally:release()

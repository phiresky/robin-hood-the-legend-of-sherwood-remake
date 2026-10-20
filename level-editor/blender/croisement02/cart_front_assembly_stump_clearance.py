"""Find source-projection-preserving front assembly depth outside the current stump."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-assembly-stump-clearance-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v3/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());names=['Wheel rim 0 1','Wheel hub and spokes 0 1',d['parts']['Front axle / near retained segment']];before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));new=set(scene.objects)-before;s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps')
 for obj in new:
  if obj.parent not in new:obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 bpy.context.view_layer.update();vv=[];ff=[]
 for obj in new:
  if obj.type!='MESH':continue
  off=len(vv);vv.extend([obj.matrix_world@v.co for v in obj.data.vertices]);ff.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 fixed=BVHTree.FromPolygons(vv,ff);poses={};rows=[]
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={n:scene.objects[n].matrix_world.copy()for n in names};points=[];faces=[]
  for name in names:
   obj=scene.objects[name];off=len(points);points.extend([obj.matrix_world@v.co for v in obj.data.vertices]);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
  def overlaps(distance):return len(BVHTree.FromPolygons([p+ray*distance for p in points],faces).overlap(fixed))
  initial=overlaps(0);distance=0
  if initial:
   high=1
   while high<=100 and overlaps(high):high+=1
   if high>100:raise RuntimeError(f'No clear depth for tick{tick}')
   low=high-1
   for _ in range(16):
    mid=(low+high)/2
    if overlaps(mid):low=mid
    else:high=mid
   distance=high+.001
  shift=ray*distance;rows.append({'tick':tick,'before_intersections':initial,'camera_depth_shift':distance,'world_shift':list(shift),'after_intersections':overlaps(distance),'minimum_ground_z':min(p.z+shift.z for p in points),'native_projection_delta':abs(-shift.y*s-shift.z*c)})
  for name in names:poses[tick][name]=Matrix.Translation(shift)@poses[tick][name]
 for tick in range(60,100):
  for name in names:
   obj=scene.objects[name];obj.matrix_world=poses[tick][name];obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);report={'status':'PRIVATE_CLEARANCE_DEPTH_HYPOTHESIS','records':rows,'limits':['Endpoint geometry pose now differs from frozen upright wheel, preserving native orthographic projection. Requires review.','A positive ground gap may mean support against stump rather than terrain; contact/stability must be reviewed, not automatically accepted.','Greedy per-frame depth solution may have abrupt motion; no continuity proof.','This holds assembly shape fixed; no shrinkage or silhouette edits.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['tick'],r['camera_depth_shift'],r['minimum_ground_z'])for r in rows if r['camera_depth_shift']])
finally:release()

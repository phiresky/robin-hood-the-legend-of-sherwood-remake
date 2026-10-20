"""Keep front wheel grounded and search a sliding attached shaft clear of the stump."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-global-plane-running-gear-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-assembly-stump-clearance-v1/candidate.blend'));scene=bpy.context.scene;bpy.context.view_layer.update();vv=[];ff=[]
 for obj in scene.objects:
  if obj.type!='MESH'or 'Logging Clearing Stumps'not in obj.name:continue
  off=len(vv);vv.extend([obj.matrix_world@v.co for v in obj.data.vertices]);ff.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 fixed=BVHTree.FromPolygons(vv,ff);bpy.ops.wm.open_mainfile(filepath=str(B/'front-global-contact-plane-path-v1/baked/candidate.blend'));newposes={}
 for tick in range(60,100):
  bpy.context.scene.frame_set(tick+1);bpy.context.view_layer.update();newposes[tick]={n:bpy.data.objects[n].matrix_world.copy()for n in ['Wheel rim 0 1','Wheel hub and spokes 0 1']}
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-release-path-search-v1/candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());wheel=['Wheel rim 0 1','Wheel hub and spokes 0 1'];shaft=d['parts']['Front axle / near retained segment'];names=wheel+[shaft];s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));poses={};rows=[];options=sorted([((x*x+(y*s)**2)**.5,Vector((float(x),float(y),0)))for x in np.arange(-4,4.001,.25)for y in np.arange(-4,4.001,.25)],key=lambda x:x[0])
 for tick in range(60,100):scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={n:scene.objects[n].matrix_world.copy()for n in names}
 for tick,base in poses.items():
  delta=newposes[tick][wheel[0]]@base[wheel[0]].inverted();base[shaft]=delta@base[shaft]
  for n in wheel:base[n]=newposes[tick][n].copy()
  local={n:[v.co.copy()for v in scene.objects[n].data.vertices]for n in names};faces={n:[list(f.vertices)for f in scene.objects[n].data.polygons]for n in names};points={n:[base[n]@v for v in local[n]]for n in names};ground=min(p.z for n in wheel for p in points[n]);groundshift=ray*(-ground/s)if abs(ground)>.001 else Vector();
  for n in names:base[n]=Matrix.Translation(groundshift)@base[n];points[n]=[p+groundshift for p in points[n]]
  def count(n,shift):return len(BVHTree.FromPolygons([p+shift for p in points[n]],faces[n]).overlap(fixed))
  chosen=None
  candidates=[(0,Vector((-.75,1,0)))]if tick>=84 else options
  for cost,shift in candidates:
   if all(count(n,shift)==0 for n in wheel):chosen=shift;break
  if chosen is None:rows.append({'tick':tick,'status':'NO_WHEEL_GROUND_TRANSLATION_WITHIN4'});continue
  for n in names:base[n]=Matrix.Translation(chosen)@base[n];points[n]=[p+chosen for p in points[n]]
  cloud=np.array(points[shaft]);center=Vector((cloud.min(0)+cloud.max(0))/2);wc=np.array(points[wheel[0]]);wheelcenter=Vector((wc.min(0)+wc.max(0))/2);_,_,basis=np.linalg.svd(cloud-cloud.mean(0),full_matrices=False);axis=Vector(basis[0]);
  if axis.dot(wheelcenter-center)<0:axis=-axis
  slide=None
  for distance in np.arange(0,36.001,.25):
   shift=axis*float(distance)
   if min(p.z+shift.z for p in points[shaft])<-.001:continue
   if abs(axis.dot(center+shift-wheelcenter))>21.1:continue
   if count(shaft,shift)==0:slide=shift;break
  if slide is not None:base[shaft]=Matrix.Translation(slide)@base[shaft]
  rows.append({'tick':tick,'status':'CLEAR'if slide is not None else 'NO_ATTACHED_SHAFT_SLIDE','wheel_translation':list(chosen),'wheel_native_shift':[chosen.x,-chosen.y*s],'ground_depth_correction':list(groundshift),'shaft_slide':list(slide)if slide is not None else None})
 previous={}
 for tick,parts in poses.items():
  for n,mat in parts.items():
   obj=scene.objects[n];obj.matrix_world=mat
   if n in previous and obj.rotation_quaternion.dot(previous[n])<0:obj.rotation_quaternion.negate()
   previous[n]=obj.rotation_quaternion.copy();obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);(O/'report.json').write_text(json.dumps({'status':'PRIVATE_FRONT_CONTACT_SEARCH','records':rows,'limits':['Shaft slides along its axis and remains within hub contact span. Source/phase and smoothness still need review.','Wheel ground-plane shifts are disclosed, not exact silhouette preservation. Endpoint uses separately frozen0.944px correction.','Only stump and flat terrain checked here; fullgear/body/swept contacts pending.']},indent=2)+'\n');print([r for r in rows if r['status']!='CLEAR'or r['wheel_translation']!=[0,0,0]or r['shaft_slide']!=[0,0,0]])
finally:release()

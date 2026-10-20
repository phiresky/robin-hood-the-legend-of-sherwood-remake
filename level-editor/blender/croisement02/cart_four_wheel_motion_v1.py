"""Retain four original wheel assemblies through the full inferred breakup interval."""
import argparse,json,math,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'four-wheel-motion-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 from PIL import Image,ImageDraw
 groups={(axle,side):[f'Wheel {part} {axle} {side}'for part in['rim','hub and spokes']]for axle in[0,76]for side in[-1,1]};poses={};local={};faces={}
 def capture(names):
  bpy.context.view_layer.update();return {n:bpy.data.objects[n].matrix_world.copy()for n in names}
 for axle,folder in[(0,'rigid-front-breakup-candidate-v4'),(76,'rear-wheel-rigid-transition-v5')]:
  bpy.ops.wm.open_mainfile(filepath=str(B/folder/'candidate.blend'));names=groups[axle,1]
  for tick in range(60,100):bpy.context.scene.frame_set(tick+1);poses.setdefault(tick,{}).update(capture(names))
 bpy.ops.wm.open_mainfile(filepath=str(B/'combined-early-breakup-v1/candidate.blend'))
 for tick in range(60,66):
  bpy.context.scene.frame_set(tick+1)
  for axle in[0,76]:poses.setdefault(tick,{}).update(capture(groups[axle,-1]))
 bpy.ops.wm.open_mainfile(filepath=str(B/'far-wheel-flat-rest-refinement-v2/candidate.blend'));end=capture(groups[0,-1]+groups[76,-1]);endlocal={n:[v.co.copy()for v in bpy.data.objects[n].data.vertices]for n in end}
 # Infer a rigid airborne continuation only after the source-constrained early body phase.
 for axle in[0,76]:
  names=groups[axle,-1];rim=names[0];points=endlocal[rim];lc=sum(points,Vector())/len(points);start=poses[65][rim];finish=end[rim];startcenter=start@lc;endcenter=finish@lc;q0=start.to_quaternion();q1=finish.to_quaternion();offsets={n:start.inverted()@poses[65][n]for n in names}
  for tick in range(66,100):
   t=min(1,(tick-65)/21);u=t*t*(3-2*t);q=q0.slerp(q1,u);center=startcenter.lerp(endcenter,u);center.z+=35*math.sin(math.pi*t);mat=Matrix.Translation(center)@q.to_matrix().to_4x4()@Matrix.Translation(-lc)
   for name in names:poses[tick][name]=mat@offsets[name]
 # Retain source meshes; write transforms on each rigid mesh, without remeshing or scaling.
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);names=[n for group in groups.values()for n in group]
 for obj in list(scene.objects):
  if obj.type=='MESH':obj.hide_render=obj.name not in names
 for name in names:
  obj=scene.objects[name];obj.animation_data_clear();obj.parent=None;obj.rotation_mode='QUATERNION';local[name]=[v.co.copy()for v in obj.data.vertices];faces[name]=[list(f.vertices)for f in obj.data.polygons]
 rows=[];ground_lifts=[]
 for tick in range(60,100):
  # An orthographic-depth lift fixes only inferred far-wheel ground intersections.
  for axle in[0,76]:
   group=groups[axle,-1];minimum=min((poses[tick][n]@v).z for n in group for v in local[n]);lift=max(0,-minimum+.0001)if tick>65 else 0
   if lift:
    for name in group:poses[tick][name]=Matrix.Translation((0,0,lift))@poses[tick][name]
   ground_lifts.append({'tick':tick,'axle':axle,'vertical_lift':lift})
  trees={};mins={}
  for key,group in groups.items():
   vv=[];ff=[]
   for name in group:
    obj=scene.objects[name];obj.matrix_world=poses[tick][name];obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1);off=len(vv);vv.extend([poses[tick][name]@v for v in local[name]]);ff.extend([[off+i for i in f]for f in faces[name]])
   trees[str(key)]=BVHTree.FromPolygons(vv,ff);mins[str(key)]=min(v.z for v in vv)
  keys=list(trees);pairs={f'{x}/{y}':len(trees[x].overlap(trees[y]))for i,x in enumerate(keys)for y in keys[i+1:]};rows.append({'tick':tick,'minimum_z':mins,'pair_surface_intersections':pairs})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_start=61;scene.frame_end=100;scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 scene.render.resolution_x=scene.render.resolution_y=320;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=300;ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));target=Vector((1290,-555,35));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();sheet=Image.new('RGB',(1280,640),'#122337')
 for i,tick in enumerate([60,65,70,75,80,85,90,99]):
  scene.frame_set(tick+1);scene.render.filepath=str(O/f'tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(tick),fill='white');sheet.paste(im,((i%4)*320,(i//4)*320))
 sheet.save(O/'native-eight-times.png');report={'status':'PRIVATE_FOUR_WHEEL_TRAJECTORY_DIAGNOSTIC','source_geometry_preserved':True,'near_front_source':'rigid-front-breakup-candidate-v4','near_rear_source':'rear-wheel-rigid-transition-v5','far_rest_source':'far-wheel-flat-rest-refinement-v2','ground_lifts':ground_lifts,'samples':rows,'limits':['Far-wheel66..86 paths are inferred, not source-qualified;35-unit airborne arc is a private candidate.','Only wheel-pair triangle intersections and groundz0 sampled. Body, axle, stumps, terrain and swept motion remain unaudited.','All4 wheels persist; isolated display is not complete cart animation.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n')
finally:release()

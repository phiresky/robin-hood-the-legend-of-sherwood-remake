"""Private full-size rear-wheel transition with explicitly inferred occluded poses."""
import argparse,json,math,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rear-wheel-rigid-transition-v4';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Quaternion
 from mathutils.bvhtree import BVHTree
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();parts=[scene.objects[f'Wheel {name} 76 1']for name in ['rim','hub and spokes']];world0={o.name:[o.matrix_world@v.co for v in o.data.vertices]for o in parts};pivot=parts[0].parent;center0=pivot.matrix_world.translation.copy();q0=pivot.rotation_quaternion.copy();parent_offset=pivot.parent.matrix_world.translation.copy();pivot.parent.animation_data_clear();pivot.animation_data_clear();pivot.rotation_quaternion=q0
 for obj in scene.objects:
  if obj.type=='MESH':obj.hide_render=obj not in parts
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));normal=Vector((math.sqrt(3)/2,-.5,0));tilt=normal.rotation_difference(Vector((0,0,-1)));q1=tilt@q0;x0=center0.x;y0=-center0.y*s-center0.z*c;seeds=np.array([[60,x0,y0],[63,1280,266],[66,1302,274],[69,1330,296],[72,1352,310],[76,1356,320],[99,1356,320]]);records=[];edge=json.loads((B/'rear-wheel-early-edge-fit-v1/report.json').read_text())['records'];previous=normal.copy()
 for tick in range(60,100):
  factor=min(1,max(0,(tick-67)/9));v=edge[tick-60]['fit']if tick<=67 else edge[7]['fit'];minor=v[2]*(1-factor)+22*s*factor;angle=v[3]*(1-factor)+math.pi*factor;screen_minor=-math.sin(angle)*Vector((1,0,0))+math.cos(angle)*Vector((0,-s,-c));options=[]
  for sign in [-1,1]:
   n=math.sqrt(1-(minor/22)**2)*screen_minor+sign*(minor/22)*Vector((0,-c,s))
   if n.dot(previous)<0:n=-n
   options.append(n)
  chosen=max(options,key=lambda n:n.dot(previous));previous=chosen;pivot.rotation_quaternion=normal.rotation_difference(chosen)@q0;pivot.location=-parent_offset;bpy.context.view_layer.update();h=-min((o.matrix_world@v.co).z for o in parts for v in o.data.vertices);x=float(np.interp(tick,seeds[:,0],seeds[:,1]));y=float(np.interp(tick,seeds[:,0],seeds[:,2]));
  if 61<=tick<=67:x,y=v[:2]
  pivot.location=Vector((x,-(y+h*c)/s,h))-parent_offset
  if tick==60:pivot.location=center0-parent_offset;pivot.rotation_quaternion=q0
  pivot.keyframe_insert('location',frame=tick+1);pivot.keyframe_insert('rotation_quaternion',frame=tick+1);bpy.context.view_layer.update();records.append({'tick':tick,'center_world':list(pivot.matrix_world.translation),'source_center':[x,y],'minimum_z':min((o.matrix_world@v.co).z for o in parts for v in o.data.vertices),'plane_normal':list(chosen),'source_support':'retained approach exact'if tick==60 else 'coarse observed center'if tick in[63,66]else 'inferred through foreground occlusion'})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.view_layer.update();join=max((o.matrix_world@v.co-world0[o.name][i]).length for o in parts for i,v in enumerate(o.data.vertices));scene.frame_start=61;scene.frame_end=100;bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=200;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=65;ray=Vector((0,-c,s));sheet=Image.new('RGB',(1000,400),'#122337')
 for i,tick in enumerate([60,63,66,69,72,75,76,80,90,99]):
  scene.frame_set(tick+1);bpy.context.view_layer.update();target=pivot.matrix_world.translation.copy();scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(tick),fill='white');sheet.paste(im,(i%5*200,i//5*200))
 sheet.save(O/'ten-views.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_COARSE_REAR_TRANSITION_NOT_FINAL','join_maximum_world_vertex_error':join,'records':records,'radius_preserved':22,'limits':['Only60 exact and63/66 coarse visible centers; remaining path is inferred under stump and body occlusion.','Rigid tilt interpolation and post60 spoke phase are inferred, not source-qualified.','Flat ground contact enforced per integer frame; current terrain, between-frame collision and body/axle release not qualified.','Terminal source phase differs from prior standalone pose; must reconcile to visible spokes before review.']},indent=2)+'\n')
finally:release()

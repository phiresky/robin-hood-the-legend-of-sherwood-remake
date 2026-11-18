"""Private fixed-geometry front-wheel breakup pose hypothesis, with explicit depth ambiguity."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rigid-front-breakup-candidate-v4';O.mkdir(exist_ok=False);fit=json.loads((B/'wheel-breakup-edge-fit-v2/report.json').read_text());R=19.72279719558539;acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Quaternion,Matrix
 from PIL import Image
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-front-assembly-v3-supports/candidate.blend'));scene=bpy.context.scene;parts=[scene.objects[f'Wheel {name} 0 1']for name in ['rim','hub and spokes']];signature=lambda obj:hashlib.sha256(json.dumps(([list(v.co)for v in obj.data.vertices],[list(p.vertices)for p in obj.data.polygons]),separators=(',',':')).encode()).hexdigest();before={o.name:signature(o)for o in parts};verts=np.array([list(parts[0].matrix_world@v.co)for v in parts[0].data.vertices]);center=Vector((verts.min(0)+verts.max(0))/2);pivot=bpy.data.objects.new('Rigid near-front breakup hypothesis',None);scene.collection.objects.link(pivot);pivot.location=center;pivot.rotation_mode='QUATERNION';bpy.context.view_layer.update()
 for obj in parts:world=obj.matrix_world.copy();obj.parent=pivot;obj.matrix_world=world
 for obj in scene.objects:
  if obj.type=='MESH':obj.hide_render=obj not in parts
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));depth=np.array([0,s,c]);down=np.array([0,-c,s]);right=np.array([1,0,0]);base_normal=Vector((math.sqrt(3)/2,-.5,0));previous=np.array([math.sqrt(3)/2,0,.5]);records=[];approach=json.loads((B/'shared-wheel-approach-v1/manifest.json').read_text());join=next(x for x in approach['keys']if x['tick']==60);join_center=center+Vector(join['translation']);join_spin=-join['longitudinal_travel']/R;end_rotation=Matrix(json.loads((B/'shared-front-assembly-v3-supports/manifest.json').read_text())['rigid_rotation']).transposed();end_center=Vector((1320.6394510139792,-612.8104248046875,19.72279719558539));end_nb=end_rotation@base_normal;end_ng=np.array([end_nb.x,end_nb.z,-end_nb.y]);end_phase=math.ceil(join_spin/math.tau)*math.tau
 for row in fit['records']:
  tick=row['tick'];v=np.array(row['seed']if tick in [60,68,69,70]or tick>=84 else row['fit']);x,y,minor,angle=v;minor=min(R-.001,max(.5,minor));screen_minor=-math.sin(angle)*right+math.cos(angle)*down;options=[]
  for sign in [-1,1]:
   normal=math.sqrt(1-(minor/R)**2)*screen_minor+sign*(minor/R)*depth
   if normal@previous<0:normal=-normal
   options.append(normal)
  selected=max(options,key=lambda n:n@end_ng);blend=min(1,max(0,(tick-79)/5));selected=selected*(1-blend)+end_ng*blend;selected/=np.linalg.norm(selected)
  if tick==60:selected=np.array([math.sqrt(3)/2,0,.5])
  previous=selected;h=R*math.sqrt(max(0,1-selected[1]**2))+1.5*abs(selected[1]);gltf_center=np.array([x,h,(y+h*c)/s]);blender_center=Vector((gltf_center[0],-gltf_center[2],gltf_center[1]))
  if tick==60:blender_center=join_center;gltf_center=np.array([join_center.x,join_center.z,-join_center.y]);x=join_center.x;y=-join_center.y*s-join_center.z*c
  normal_blender=Vector((selected[0],-selected[2],selected[1]));blender_center=blender_center.lerp(end_center,blend);phase=join_spin+(end_phase-join_spin)*min(1,max(0,(tick-60)/24));pivot.location=blender_center;pivot.rotation_quaternion=base_normal.rotation_difference(normal_blender)@Quaternion(base_normal,phase);
  if tick>=84:pivot.location=end_center;pivot.rotation_quaternion=end_rotation.to_quaternion()
  bpy.context.view_layer.update();ground_lift=0.0
  if 60<tick<84:
   low=min((o.matrix_world@v.co).z for o in parts for v in o.data.vertices);ground_lift=max(0,-low+.00005);pivot.location+=Vector((0,-c,s))*(ground_lift/s)
  pivot.keyframe_insert('location',frame=tick+1);pivot.keyframe_insert('rotation_quaternion',frame=tick+1);records.append({'tick':tick,'source_center':[x,y],'minor':minor,'major_angle':angle,'normal_options_gltf':[n.tolist()for n in options],'chosen_normal_gltf':selected.tolist(),'inferred_ground_center_gltf':[pivot.location.x,pivot.location.z,-pivot.location.y],'rotation_quaternion_blender':list(pivot.rotation_quaternion),'inferred_spin_phase':phase,'native_projection_preserving_ground_lift':ground_lift,'selection':'endpoint-consistent plane branch; blend to frozen terminal transform80..84; spin continuation inferred'})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 assert before=={o.name:signature(o)for o in parts};scene.render.fps=25;scene.frame_start=61;scene.frame_end=100;bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=240;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=65;ray=Vector((0,-c,s));sheet=Image.new('RGB',(1200,480),'#122337')
 for i,tick in enumerate([60,65,68,70,71,73,75,80,84,99]):
  scene.frame_set(tick+1);bpy.context.view_layer.update();target=pivot.location.copy();scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),(i%5*240,i//5*240))
 sheet.save(O/'source-camera-ten.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_POSE_HYPOTHESIS_REVIEW_PENDING','model_sha256':hashlib.sha256((O/'candidate.blend').read_bytes()).hexdigest(),'rigid_geometry_unchanged':True,'radius':R,'records':records,'limits':['Not integrated; isolated front wheel only. Existing40frame image-edge fits constrain silhouette, not source texture phase.','Branch chosen by continuity, not recovered depth evidence. Ground height is flat-ground inference; actual terrain and collisions unqualified.','Spoke angular spin and texture ownership unresolved. Other three wheels and body transition remain separate.','Frame60 retains approach transform;84..99 uses inverse shared-front rotation and frozen terminal center. Intermediate spin continues to next full turn as explicit inference, pending source phase review.']},indent=2)+'\n')
finally:release()

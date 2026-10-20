"""Combine source-constrained early body and near wheels, retaining far wheels/axles."""
import argparse,json,math,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'combined-early-breakup-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Quaternion,Matrix
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();root=scene.objects['Source tracked cart approach'];root.animation_data_clear();root_offset=root.matrix_world.translation.copy();existing=[o for o in scene.objects if o.type=='MESH'];before={o.name:np.array([list(o.matrix_world@v.co)for v in o.data.vertices])for o in existing};sig=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons]),separators=(',',':')).encode()).hexdigest();signatures={o.name:sig(o)for o in existing}
 with bpy.data.libraries.load(str(B/'forward-platform-candidate-v2/candidate.blend'),link=False)as(data_from,data_to):data_to.objects=[n for n in data_from.objects if n.startswith('Forward deck plank')or n.startswith('Forward platform bearer')]
 added=[]
 for obj in data_to.objects:scene.collection.objects.link(obj);obj.parent=root;obj.matrix_parent_inverse=Matrix.Identity(4);added.append(obj)
 bpy.context.view_layer.update();fit=json.loads((B/'body-rigid-source-fit-v2/report.json').read_text());center=Vector(fit['pivot_world']);body=bpy.data.objects.new('Early body with retained far wheels and axles',None);scene.collection.objects.link(body);body.parent=root;body.location=center-root_offset;bpy.context.view_layer.update();body_initial=body.location.copy()
 for obj in list(scene.objects):
  if obj==body or obj.parent!=root:continue
  if obj.name in ['Rigid wheel pivot 0 1','Rigid wheel pivot 76 1']:continue
  obj.parent=body;obj.matrix_parent_inverse=Matrix.Translation(-body_initial)@obj.matrix_parent_inverse
 bpy.context.view_layer.update();join_error=max(float(np.max(np.abs(np.array([list(o.matrix_world@v.co)for v in o.data.vertices])-before[o.name])))for o in existing);front=json.loads((B/'rigid-front-breakup-candidate-v2/report.json').read_text())['records'];rear=json.loads((B/'rear-wheel-rigid-transition-v5/report.json').read_text())['records'];pivots={axle:scene.objects[f'Rigid wheel pivot {axle} 1']for axle in[0,76]};qjoin={axle:p.rotation_quaternion.copy()for axle,p in pivots.items()}
 for pivot in pivots.values():pivot.animation_data_clear()
 for obj in scene.objects:
  if obj.name.startswith('Rigid wheel pivot')and obj not in pivots.values():obj.animation_data_clear()
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));base_normal=Vector((math.sqrt(3)/2,-.5,0));body.rotation_mode='QUATERNION';rows=[];body_meshes=[o for o in existing+added if not(o.name.startswith('Wheel')and o.name.endswith(' 1'))]
 for row in fit['records']:
  tick=row['tick']
  if 'rotation_vector'not in row:continue
  rv=Vector(row['rotation_vector']);q=Quaternion(rv.normalized(),rv.length)if rv.length else Quaternion();body.rotation_quaternion=q;screen=row['screen_translation'];shift=Vector((screen[0],-s*screen[1],-c*screen[1]));body.location=body_initial+shift;bpy.context.view_layer.update()
  if tick!=60:
   lowest=min((o.matrix_world@v.co).z for o in body_meshes for v in o.data.vertices);body.location+=ray*(-lowest/s)
  for axle,records in[(0,front),(76,rear)]:
   pose=records[tick-60];pivot=pivots[axle]
   if tick==60:pivot.rotation_quaternion=qjoin[axle]
   else:
    if axle==0:n=pose['chosen_normal_gltf'];normal=Vector((n[0],-n[2],n[1]));cc=pose['inferred_ground_center_gltf'];location=Vector((cc[0],-cc[2],cc[1]))
    else:normal=Vector(pose['plane_normal']);location=Vector(pose['center_world'])
    pivot.location=location-root_offset;pivot.rotation_quaternion=base_normal.rotation_difference(normal)@qjoin[axle]
   pivot.keyframe_insert('location',frame=tick+1);pivot.keyframe_insert('rotation_quaternion',frame=tick+1)
  body.keyframe_insert('location',frame=tick+1);body.keyframe_insert('rotation_quaternion',frame=tick+1);bpy.context.view_layer.update();rows.append({'tick':tick,'body_source_max_pixel_error':row['maximum_pixel_error'],'body_camera_depth_inferred_from_lowest_far_wheel_or_body':True,'minimum_body_far_wheel_z':min((o.matrix_world@v.co).z for o in body_meshes for v in o.data.vertices)})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 assert signatures=={o.name:sig(o)for o in existing};scene.frame_start=61;scene.frame_end=66;scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=300;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=240;sheet=Image.new('RGB',(900,300),'#122337')
 for i,tick in enumerate([60,63,65]):
  scene.frame_set(tick+1);bpy.context.view_layer.update();target=body.matrix_world.translation;scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'native-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(tick),fill='white');sheet.paste(im,(i*300,0))
 sheet.save(O/'native-three.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_COMBINED_EARLY_BREAKUP_60_TO65','retained_geometry_local_exact':True,'all_four_wheels_and_both_axles_retained':True,'join_max_world_coordinate_error':join_error,'body_records':rows,'limits':['Only60..65 source-constrained early body phase; later body/fracture unresolved.','Far wheels remain with body and axles; grounded depth inferred. Source phase, axle-release and surface collisions need checks.','Added forward platform remains geometry-approval pending.','Source artwork target17 contains actors/cask/ropes outside this body rig. Timing unchanged.']},indent=2)+'\n')
finally:release()

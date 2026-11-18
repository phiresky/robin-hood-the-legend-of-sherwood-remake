"""Retain body surface identities while testing source-tracked collapse poses."""
import argparse, hashlib, json, math, shutil, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'retained-pose-v1';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10 GiB guard')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Matrix,Vector,Quaternion
 from PIL import Image,ImageDraw
 src=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';bpy.ops.wm.open_mainfile(filepath=str(src/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();old=scene.objects['Source tracked cart approach'];old.animation_data_clear()
 with bpy.data.libraries.load(str(src/'forward-platform-candidate-v2/candidate.blend'),link=False)as(fr,to):to.objects=[n for n in fr.objects if n.startswith('Forward deck plank')or n.startswith('Forward platform bearer')]
 for obj in to.objects:scene.collection.objects.link(obj);obj.parent=old;obj.matrix_parent_inverse=Matrix.Identity(4)
 bpy.context.view_layer.update();body=[o for o in list(scene.objects)if o.type=='MESH'and not any(n in o.name.lower()for n in ['wheel','axle','bearing','harness'])]
 for obj in list(scene.objects):
  if obj.type=='MESH'and obj not in body:bpy.data.objects.remove(obj,do_unlink=True)
 fit=json.loads((B/'dense-roof-v1/survivor-fit.json').read_text());pivot=Vector(fit['pivot_world']);root=bpy.data.objects.new('Retained body source motion hypothesis',None);scene.collection.objects.link(root);root.location=pivot;root.rotation_mode='QUATERNION';bpy.context.view_layer.update()
 signature=lambda o:hashlib.sha256(np.array([list(v.co)for v in o.data.vertices],dtype=np.float64).tobytes()).hexdigest();before={o.name:signature(o)for o in body}
 for obj in body:
  world=obj.matrix_world.copy();obj.parent=root;obj.matrix_world=world
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));rows=[]
 for rec in fit['records']:
  rv=Vector(rec['rotation_vector']);root.rotation_quaternion=Quaternion(rv.normalized(),rv.length)if rv.length else Quaternion();sx,sy=rec['screen_translation'];root.location=pivot+Vector((sx,-s*sy,-c*sy));bpy.context.view_layer.update();minimum=min((o.matrix_world@v.co).z for o in body for v in o.data.vertices)
  if rec['tick']>60:root.location-=ray*(minimum/s)
  root.keyframe_insert('location',frame=rec['tick']+1);root.keyframe_insert('rotation_quaternion',frame=rec['tick']+1);rows.append({**rec,'inferred_camera_depth_shift':-minimum/s if rec['tick']>60 else 0})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 assert before=={o.name:signature(o)for o in body};scene.frame_start=61;scene.frame_end=100;scene.frame_set(100);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 scene.render.resolution_x=scene.render.resolution_y=480;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=240;target=Vector((1270,-270/s,0));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler()
 for tick in [60,65,69,75,99]:
  scene.frame_set(tick+1);bpy.context.view_layer.update();scene.render.filepath=str(O/f'native-{tick}.png');bpy.ops.render.render(write_still=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_RETAINED_BODY_POSE_TEST_NOT_FRACTURE_OR_APPROVAL_READY','objects':before,'local_geometry_unchanged':True,'records':rows,'limits':['Whole body rigid motion is a diagnostic only: final fragmentation and stump collision not implemented.','Camera depth grounded by lowest retained body point; running gear excluded.','Five reciprocal roof features constrain projection but do not prove physical correspondence.','Early65 join differs from prior fit and must be reconciled.','Pending forward-platform geometry is included as an explicitly unapproved input.']},indent=2)+'\n')
finally:release()

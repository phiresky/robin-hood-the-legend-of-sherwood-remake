"""Key and reopen 18 persistent rigid log meshes on the native 25 Hz clock."""
from pathlib import Path
import sys,json,hashlib,shutil
import numpy as np
import bpy
from mathutils import Matrix
from scipy.spatial import cKDTree
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'))
from render_slots import acquire,release
args=sys.argv[sys.argv.index('--')+1:];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';I=D/args[0];O=D/args[1];O.mkdir(exist_ok=False);m=json.loads((I/'motion.json').read_text());src=json.loads((D/'source-short-blunt-left-end-v46/fit.json').read_text());M=np.array([[1,0,0],[0,0,-1],[0,1,0]]);model=D/'approved-v46-texture-baked-oct20-v4/model.blend'
acquire(directory=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots'))
try:
 assert shutil.disk_usage(R).free>10*1024**3;bpy.ops.wm.open_mainfile(filepath=str(model));scene=bpy.context.scene;scene.name="Croisement02 log trap release";scene.render.fps=100;scene.render.fps_base=1;scene.frame_start=0;scene.frame_end=348;objects=[bpy.data.objects[f'Source-sized static log {i:02d}']for i in range(18)];base=[o.matrix_world.copy()for o in objects];prev=[None]*18
 for o in objects:o.animation_data_clear();o.rotation_mode='QUATERNION'
 for sample in m['samples']:
  frame=4*sample['tick']
  for i,(o,p)in enumerate(zip(objects,sample['poses'])):
   rot=np.array(p['rotation']);translation=np.array(p['center'])-rot@np.array(p['source_center']);delta=np.eye(4);delta[:3,:3]=M@rot@M.T;delta[:3,3]=M@translation;loc,q,scale=(Matrix(delta.tolist())@base[i]).decompose()
   if prev[i]is not None and q.dot(prev[i])<0:q.negate()
   prev[i]=q.copy();o.location=loc;o.rotation_quaternion=q;o.scale=scale;o.keyframe_insert('location',frame=frame);o.keyframe_insert('rotation_quaternion',frame=frame)
 for o in objects:
  action=o.animation_data.action
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(0);bpy.ops.file.pack_all();bpy.ops.wm.save_as_mainfile(filepath=str(O/'model.blend'));bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'));scene=bpy.context.scene;errors=[]
 for sample in m['samples']:
  scene.frame_set(int(round(4*sample['tick'])));bpy.context.view_layer.update();worst=0.
  for i,p in enumerate(sample['poses']):
   obj=bpy.data.objects[f'Source-sized static log {i:02d}'];actual=np.array([obj.matrix_world@v.co for v in obj.data.vertices]);expected=((np.array(src['custom_vertices'][i])-p['source_center'])@np.array(p['rotation']).T+p['center'])@M.T;worst=max(worst,float(cKDTree(expected).query(actual)[0].max()))
  assert worst<.001,(sample['tick'],worst);errors.append({'tick':sample['tick'],'max_saved_world_vertex_error':worst})
 objects=[bpy.data.objects[f'Source-sized static log {i:02d}']for i in range(18)];scene.frame_set(0);bpy.ops.object.select_all(action='DESELECT')
 for obj in objects:obj.select_set(True)
 bpy.context.view_layer.objects.active=objects[0];bpy.ops.export_scene.gltf(filepath=str(O/'model.glb'),export_format='GLB',use_selection=True,export_animations=True,export_animation_mode='SCENE',export_anim_scene_split_object=False,export_anim_slide_to_zero=True,export_frame_range=True,export_force_sampling=True,export_yup=True,export_extras=True,export_cameras=False,export_lights=False)
 (O/'validation.json').write_text(json.dumps({'status':'PRIVATE_SAVED_RIGID_MOTION_REQUIRES_VISUAL_REVIEW','motion_source_sha256':hashlib.sha256((I/'motion.json').read_bytes()).hexdigest(),'model_sha256':hashlib.sha256((O/'model.blend').read_bytes()).hexdigest(),'glb_sha256':hashlib.sha256((O/'model.glb').read_bytes()).hexdigest(),'pieces':18,'source_clock_hz':25,'key_clock_hz':100,'samples':errors,'limitations':['Inferred kinematic depth and rigid trajectories; no physical-simulator fidelity claimed.','Static appearance retained; newly exposed terminal contact faces need separate texture approval.','GLB playback verification remains separate from saved Blender vertex audit.']},indent=2)+'\n')
finally:release()

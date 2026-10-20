"""Build center-pivot fragment motion, preserving retained mesh coordinates."""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'bed-center-pivot-motion-v1';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10GiB free required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Matrix,Vector
 src=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';bpy.ops.wm.open_mainfile(filepath=str(src/'combined-early-breakup-v1/candidate.blend'));early=bpy.context.scene;join=[]
 for tick in range(60,66):early.frame_set(tick+1);bpy.context.view_layer.update();join.append(early.objects['Cart bed'].matrix_world.copy())
 relative=[matrix@join[0].inverted()for matrix in join];bpy.ops.wm.open_mainfile(filepath=str(B/'bed-depth-seated-v1/candidate.blend'));scene=bpy.context.scene;names=[r['name']for r in json.loads((B/'bed-depth-seated-v1/report.json').read_text())['rows']];objects=[scene.objects[name]for name in names];initial={};terminal={}
 scene.frame_set(61);bpy.context.view_layer.update()
 for ob in objects:initial[ob.name]=ob.matrix_world.copy()
 scene.frame_set(100);bpy.context.view_layer.update()
 for ob in objects:terminal[ob.name]=ob.matrix_world.copy()
 signature=lambda ob:hashlib.sha256(np.array([list(v.co)for v in ob.data.vertices],dtype='<f8').tobytes()+json.dumps([list(f.vertices)for f in ob.data.polygons]).encode()).hexdigest();before={ob.name:signature(ob)for ob in objects};bindings=[]
 for ob in objects:
  points=np.array([list(v.co)for v in ob.data.vertices]);center=Vector((points.min(0)+points.max(0))/2);pivot=bpy.data.objects.new('Physical center / '+ob.name,None);scene.collection.objects.link(pivot);pivot.rotation_mode='QUATERNION';ob.animation_data_clear();ob.parent=pivot;ob.matrix_parent_inverse=Matrix.Identity(4);ob.matrix_basis=Matrix.Translation(-center);start=relative[-1]@initial[ob.name]@Matrix.Translation(center);end=terminal[ob.name]@Matrix.Translation(center);p0,q0,scale=start.decompose();p1,q1,_=end.decompose();is_connected=ob.name.startswith('Retained bed')and not ob.name.endswith('piece 1');release=66 if is_connected else 68;settle=78 if is_connected else 82;arc=0 if is_connected else (14 if 'bearer'in ob.name else 22)
  for tick in range(60,100):
   if tick<=65:matrix=relative[tick-60]@initial[ob.name]@Matrix.Translation(center);pos,quat,_=matrix.decompose()
   else:
    t=max(0,min(1,(tick-release)/(settle-release)));blend=t*t*(3-2*t);pos=p0.lerp(p1,blend);pos.z+=math.sin(math.pi*t)*arc;quat=q0.slerp(q1,blend)
   pivot.location=pos;pivot.rotation_quaternion=quat;pivot.scale=scale;pivot.keyframe_insert('location',frame=tick+1);pivot.keyframe_insert('rotation_quaternion',frame=tick+1);pivot.keyframe_insert('scale',frame=tick+1)
  bindings.append({'mesh':ob.name,'pivot':pivot.name,'static_child_offset':list(-center),'release_tick':release,'settle_tick':settle,'inferred_arc_height':arc,'scope':'provisional source-timed path; not collision or source-fit validated'})
 for action in bpy.data.actions:
  for layer in action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for fc in bag.fcurves:
      for k in fc.keyframe_points:k.interpolation='LINEAR'
 scene.frame_start=61;scene.frame_end=100;scene.frame_set(100);bpy.context.view_layer.update();end_errors={ob.name:float(np.max(np.abs(np.array(ob.matrix_world)-np.array(terminal[ob.name]))))for ob in objects};assert max(end_errors.values())<.001;assert before=={ob.name:signature(ob)for ob in objects};bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_CENTER_PIVOT_MOTION_REQUIRES_SOURCE_AND_SWEEP_VALIDATION','bindings':bindings,'terminal_world_matrix_error':end_errors,'mesh_geometry_exact':before,'limits':['Only retained bed/deck fragments; cabin walls, canopy, running gear and harness excluded.','Tick65 matches existing early body transform; all subsequent trajectories are explicitly inferred.','No source-fit, contact or subframe-clearance claim until independent audit.']},indent=2)+'\n')
finally:release()

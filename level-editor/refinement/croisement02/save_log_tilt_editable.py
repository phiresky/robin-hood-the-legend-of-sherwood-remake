"""Reopen the private GLB clip, audit evaluated geometry, and retain an editable.

This is a reconstruction check only, never a motion or appearance approval.
"""
from pathlib import Path
import sys,argparse,json,hashlib
import numpy as np
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'depth-tilt-saved-motion-v1';sys.path.insert(0,str(ROOT/'level-editor/refinement'))
import render_slots
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);assert args.shared_pool.is_dir();render_slots.POOL=args.shared_pool
source=O/'private-log-motion.glb';receipt=json.loads((O/'reconstruction.json').read_text());assert hashlib.sha256(source.read_bytes()).hexdigest()==receipt['model_sha256'];motion=json.loads((D/'depth-tilt-support-validation-v1/motion.json').read_text());assert hashlib.sha256((D/'depth-tilt-support-validation-v1/motion.json').read_bytes()).hexdigest()==receipt['motion_sha256'];base=json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text());binding=np.array(base['binding']['position'])
render_slots.acquire()
try:
 import bpy
 bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(source));objects=[bpy.data.objects.get(b['name'])for b in base['bodies']];assert all(o is not None and o.type=='MESH'for o in objects)
 starts=[]
 for o in objects:
  assert o.animation_data is not None
  if o.animation_data.action:starts.append(float(o.animation_data.action.frame_range[0]))
  for track in o.animation_data.nla_tracks:
   for strip in track.strips:starts.append(float(strip.frame_start))
 assert starts,'Imported motion has no action or NLA keys';start=min(starts);rows=[]
 for sample in motion['samples']:
  f=start+sample['tick'];scene.frame_set(int(f),subframe=f-int(f));bpy.context.view_layer.update();deps=bpy.context.evaluated_depsgraph_get();errors=[]
  for body,pose,obj in zip(base['bodies'],sample['poses'],objects):
   evaluated=obj.evaluated_get(deps);mesh=evaluated.to_mesh();actual=np.array([evaluated.matrix_world@v.co for v in mesh.vertices]);evaluated.to_mesh_clear();expected=(np.array(body['vertices'])-body['center'])@np.array(pose['rotation']).T+pose['center']-binding;expected=np.column_stack([expected[:,0],-expected[:,2],expected[:,1]]);distance=np.linalg.norm(actual[:,None,:]-expected[None,:,:],axis=2);error=max(float(distance.min(0).max()),float(distance.min(1).max()));errors.append(error)
  rows.append({'tick':sample['tick'],'frame':f,'maximum_world_vertex_error':max(errors),'per_body_errors':errors});assert max(errors)<.002,rows[-1]
 for image in bpy.data.images:
  if image.source=='FILE' and not image.packed_file:image.pack()
 scene.frame_start=int(start);scene.frame_end=int(start+87);scene.frame_set(int(start));scene['refinement_status']='PRIVATE UNQUALIFIED MOTION: retained endpoint geometry still pending; appearance and contacts not approved';scene['native_clock_binding']='Sampled diagnostic clip only; native stages held separately';target=O/'private-log-motion-editable.blend';bpy.ops.wm.save_as_mainfile(filepath=str(target));report={'status':'PRIVATE_EDITABLE_RECONSTRUCTION_VERIFIED_NOT_MOTION_PASS','source_glb_sha256':receipt['model_sha256'],'blend_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'start_frame':start,'samples':rows,'maximum_vertex_error':max(r['maximum_world_vertex_error']for r in rows),'limits':receipt['limitations']};(O/'editable-readback.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items()if k!='samples'}))
finally:render_slots.release()

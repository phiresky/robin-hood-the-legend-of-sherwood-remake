"""Reuse complete initial rear wheel at a private stump-occluded terminal hypothesis."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rear-wheel-rigid-rest-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from PIL import Image
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-front-assembly-v3-supports/candidate.blend'));scene=bpy.context.scene;parts=[scene.objects[f'Wheel {name} 76 1']for name in ['rim','hub and spokes']];sig=lambda obj:hashlib.sha256(json.dumps(([list(v.co)for v in obj.data.vertices],[list(f.vertices)for f in obj.data.polygons]),separators=(',',':')).encode()).hexdigest();before={o.name:sig(o)for o in parts};verts=np.array([list(parts[0].matrix_world@v.co)for v in parts[0].data.vertices]);oldcenter=Vector((verts.min(0)+verts.max(0))/2);pivot=bpy.data.objects.new('Complete rear wheel inferred behind stump',None);scene.collection.objects.link(pivot);pivot.location=oldcenter;bpy.context.view_layer.update()
 for obj in parts:world=obj.matrix_world.copy();obj.parent=pivot;obj.matrix_world=world
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));pivot.rotation_mode='QUATERNION';pivot.rotation_quaternion=Vector((math.sqrt(3)/2,-.5,0)).rotation_difference(Vector((0,0,1)));pivot.location=(1356,-(320+4*c)/s,4);bpy.context.view_layer.update();assert before=={o.name:sig(o)for o in parts};contacts={o.name:min((o.matrix_world@v.co).z for v in o.data.vertices)for o in parts}
 for obj in scene.objects:
  if obj.type=='MESH':obj.hide_render=obj not in parts
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=65;sheet=Image.new('RGB',(1024,512),'#122337')
 for i in range(8):
  angle=i*math.tau/8;ray=Vector((math.sin(angle)*c,-math.cos(angle)*c,s));target=pivot.location.copy();scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),(i%4*256,i//4*256))
 sheet.save(O/'eight.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_RIGID_REAR_REST_HYPOTHESIS_CONTEXT_PENDING','radius':22,'geometry_local_values_exact':True,'source_geometry':'shared-front-assembly-v3-supports/candidate.blend retained rearwheel pair','center_world_blender':list(pivot.location),'source_center':[1356,320],'sampled_part_minimum_z':contacts,'model_sha256':hashlib.sha256((O/'candidate.blend').read_bytes()).hexdigest(),'limits':['Full left half inferred behind native foreground stump; actual stumpgeometry contact audit pending.','Original initial UV/material retained only as diagnostic; not terminal source texture approval.','This is a rigid pose hypothesis, not identity/correspondence proof or completed breakup path.','Wheel rests on protrudinghub; rim can sit above ground without floating wholebody.','No canonical or final appearance changes.']},indent=2)+'\n')
finally:release()

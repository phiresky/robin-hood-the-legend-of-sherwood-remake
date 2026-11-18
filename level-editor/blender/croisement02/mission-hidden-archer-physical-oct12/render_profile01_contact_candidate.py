"""Focused actual saved-model views of the bounded initial contact hypothesis."""
from pathlib import Path
import json,math,hashlib,bpy
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v4';OUT=B/'saved-review-v1';OUT.mkdir(exist_ok=False);model=B/'initial.glb';report=json.loads((B/'report.json').read_text());assert hashlib.sha256(model.read_bytes()).hexdigest()==report['model_sha256'];s,c=math.sin(math.radians(35)),math.cos(math.radians(35));right=Vector((1,0,0));up=Vector((0,s,c));ray=Vector((0,-c,s));rows=[]
for mode in ['textured','solid','context']:
 bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.ops.import_scene.gltf(filepath=str(model));scene=bpy.context.scene;scene.frame_set(0)
 if mode!='context':
  for obj in scene.objects:
   if obj.type=='MESH'and not obj.name.startswith('Reconstructed '):obj.hide_render=True
 if mode=='solid':
  for obj in scene.objects:
   if obj.type!='MESH' or obj.hide_render:continue
   material=bpy.data.materials.new('Neutral geometry '+obj.name);material.use_nodes=True;bsdf=material.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.4,.52,.32,1)if 'owner'in obj.name else(.4,.4,.4,1);bsdf.inputs['Roughness'].default_value=1
   for slot in obj.material_slots:slot.material=material
 scene.render.engine='CYCLES';scene.cycles.samples=16;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.render.resolution_x=512;scene.render.resolution_y=512;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.7;scene.view_settings.view_transform='Standard';scene.view_settings.look='None';bpy.ops.object.camera_add();cam=bpy.context.object;scene.camera=cam;cam.data.type='ORTHO';cam.data.clip_end=2000
 for angle in [0,45]:
  center=Vector((189,-s*125-c*552,-c*125+s*552));turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*300;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=52 if mode!='context' else 78;scene.render.filepath=str(OUT/f'{mode}-{angle}.png');bpy.ops.render.render(write_still=True);rows.append(dict(mode=mode,angle=angle,path=scene.render.filepath))
(OUT/'manifest.json').write_text(json.dumps(dict(status='PRIVATE_INITIAL_GEOMETRY_AND_ATTACHMENT_REVIEW_PENDING',model_sha256=report['model_sha256'],rows=rows,limits=['New owner bodies green in solid; complementary receivers gray.','Source colors/alpha observed; hidden rear appearance unapproved gray.','Only initial pose; all14 temporal and actual GPU gates remain.','Original camera is angle0; contextual attachment remains to be judged.']),indent=2)+'\n')

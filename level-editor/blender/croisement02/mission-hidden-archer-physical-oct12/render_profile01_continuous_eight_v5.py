from pathlib import Path
import bpy,json,math,hashlib,sys
from PIL import Image
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'continuous-volumes-v5'
phase=sys.argv[sys.argv.index('--')+1];OUT=BASE/phase/'saved-eight-v5';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
model=BASE/phase/'material-diagnostic-v5/model.blend';bpy.ops.wm.open_mainfile(filepath=str(model))
body=bpy.data.objects['Private right-supported source foliage'];mesh=body.data;known=mesh.materials[0];gray=mesh.materials[1];opaque=bpy.data.materials.new('Opaque neutral geometry diagnostic');opaque.use_nodes=True;opaque.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.42,.42,.42,1);opaque.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=1
s,c=math.sin(math.radians(35)),math.cos(math.radians(35))
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.7;scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.clip_end=2000;scene.camera=cam;ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
def render(label,angle,span,res=256):
 center=Vector((160,-s*143-c*400,-c*143+s*400));turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=span;scene.render.resolution_x=res;scene.render.resolution_y=res;scene.render.filepath=str(OUT/f'{label}.png');bpy.ops.render.render(write_still=True);raw_image=Image.open(scene.render.filepath).convert('RGBA');back=Image.new('RGBA',raw_image.size,(32,61,88,255));back.alpha_composite(raw_image);contrast=OUT/f'{label}-contrast.png';back.convert('RGB').save(contrast);rows.append(dict(view=label,path=scene.render.filepath,contrast=str(contrast)))

for i,angle in enumerate(range(0,360,45)):render(f'textured-{i}',angle,180,384)
mesh.materials[0]=opaque;mesh.materials[1]=opaque
for i,angle in enumerate(range(0,360,45)):render(f'solid-{i}',angle,180,384)
mesh.materials[0]=known;mesh.materials[1]=gray
context=B/'source-role-components-v1/tree00-source-components.glb';bpy.ops.import_scene.gltf(filepath=str(context))
for i,angle in enumerate(range(0,360,45)):render(f'context-{i}',angle,220,384)
(OUT/'manifest.json').write_text(json.dumps(dict(status='FULL_EIGHT_VIEW_SAVED_MODEL_REVIEW',phase=phase,model_sha256=sha(model),rows=rows),indent=2)+'\n')

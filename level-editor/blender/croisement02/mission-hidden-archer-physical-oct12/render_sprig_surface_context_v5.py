"""Actual saved candidate solid views and integration with retained Tree04 geometry."""
from pathlib import Path
import bpy,json,math,hashlib
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v11';OUT=BASE/'solid-and-context-review-v1';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();construction=json.loads((BASE/'construction.json').read_text());context_root=BASE/'parent-context-v5';context_report=json.loads((context_root/'report.json').read_text());assert sha(context_root/'shared.bin')==context_report['shared_buffer_sha256']
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
def setup():
 scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.55;scene.view_settings.view_transform='Standard';scene.view_settings.look='None';bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.clip_end=1500;scene.camera=cam;return scene,cam
def render(scene,cam,frame,label,x,y,depth,width,angle,resx,resy):
 center=Vector((x,-s*y-c*depth,-c*y+s*depth));turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*200;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=width;scene.render.resolution_x=resx;scene.render.resolution_y=resy;scene.render.filepath=str(OUT/f'phase-{frame:02}-{label}.png');bpy.ops.render.render(write_still=True);rows.append(dict(frame=frame,view=label,path=scene.render.filepath))
for frame in [0,7]:
 context=context_root/f'frame-{frame:02}.gltf';assert sha(context)==context_report['frames'][frame]['sha256']
 model=BASE/f'frame-{frame:02}.glb';assert sha(model)==construction['frames'][frame]['sha256']
 for mode in ['solid','textured','context']:
  bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.context.scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(model));owner=next(o for o in bpy.context.scene.objects if o.type=='MESH' and o.name.startswith('Connected source-owned foliage cluster'))
  if mode=='context':
   for o in bpy.context.scene.objects:
    if o.name.startswith('Exact outside barycentric source pieces'):o.hide_render=True
   bpy.ops.import_scene.gltf(filepath=str(context))
  elif mode=='solid':
   material=bpy.data.materials.new('Opaque neutral solid diagnostic');material.use_nodes=True;bsdf=material.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.44,.5,.36,1);bsdf.inputs['Roughness'].default_value=1
   for o in bpy.context.scene.objects:
    if o.type=='MESH':
     for slot in o.material_slots:slot.material=material
  scene,cam=setup();scene.frame_set(frame*4);actual=[float(k.value) for k in owner.data.shape_keys.key_blocks[1:]];expected=[float(frame>0 and i==frame-1) for i in range(13)];assert max(abs(a-b) for a,b in zip(actual,expected))<1e-6
  if mode in ['solid','textured']:
   if mode=='textured':scene.world.node_tree.nodes['Background'].inputs[1].default_value=0
   for i in range(8):render(scene,cam,frame,f'{mode}-{i}',508,24.5,945,36,i*45,512,512)
  else:
   scene.world.node_tree.nodes['Background'].inputs[1].default_value=0
   render(scene,cam,frame,'integrated-native',510,25,945,60,0,720,600)
   render(scene,cam,frame,'integrated-oblique',503,21,945,40,45,512,512)
   render(scene,cam,frame,'integrated-native-scale',510,25,945,60,0,60,50)
(OUT/'manifest.json').write_text(json.dumps(dict(status='PENDING_ACTUAL_SOLID_AND_INTEGRATED_CONTEXT_REVIEW',rows=rows,limits=['Only Tree04 retained crown/wood plus candidate; unrelated neighbors excluded.','Closed new owner/receiver and retained source cards remain distinct topology; attachment must be judged rather than assumed.','Receiver boundary follows actual reconstructed surface projection; CPU material/depth gaps remain disclosed in separate audit. No source fidelity pass.','Solid views deliberately replace all materials for geometry diagnosis.']),indent=2)+'\n')

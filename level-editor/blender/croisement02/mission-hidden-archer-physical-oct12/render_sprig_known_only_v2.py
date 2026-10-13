"""Actual saved candidate solid views and integration with retained Tree04 geometry."""
from pathlib import Path
import bpy,json,math,hashlib
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12';OUT=BASE/'known-only-review-v2';OUT.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();construction=json.loads((BASE/'combined-source-context-v1/report.json').read_text())
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
def setup():
 scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.55;scene.view_settings.view_transform='Standard';scene.view_settings.look='None';bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.clip_end=1500;scene.camera=cam;return scene,cam
def render(scene,cam,frame,label,x,y,depth,width,angle,resx,resy):
 center=Vector((x,-s*y-c*depth,-c*y+s*depth));turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*200;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=width;scene.render.resolution_x=resx;scene.render.resolution_y=resy;scene.render.filepath=str(OUT/f'phase-{frame:02}-{label}.png');bpy.ops.render.render(write_still=True);rows.append(dict(frame=frame,view=label,path=scene.render.filepath))
for frame in [0,7]:
 model=BASE/f'combined-source-context-v1/frame-{frame:02}.glb';assert sha(model)==construction['frames'][frame]['model']['sha256']
 for mode in ['known']:
  bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.context.scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(model));owner=next(o for o in bpy.context.scene.objects if o.type=='MESH' and o.name.startswith('Connected source-owned foliage cluster'))
  if mode!='context':
   for o in bpy.context.scene.objects:
    if o.type=='MESH' and not o.name.startswith(('Connected source-owned foliage cluster','Reconstructed complementary crown receiver')):o.hide_render=True
  if mode=='known':
   material=bpy.data.materials.new('Opaque neutral solid diagnostic');material.use_nodes=True;bsdf=material.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1
   for o in bpy.context.scene.objects:
    if o.type=='MESH':
     for slot in o.material_slots:
      if 'inferred' in slot.material.name or o.name.startswith('Reconstructed complementary crown receiver'):slot.material=material
  scene,cam=setup();scene.frame_set(frame*4);actual=[float(k.value) for k in owner.data.shape_keys.key_blocks[1:]];expected=[float(frame>0 and i==frame-1) for i in range(13)];assert max(abs(a-b) for a,b in zip(actual,expected))<1e-6
  render(scene,cam,frame,'known-native',508,24.5,945,36,0,512,512)
  render(scene,cam,frame,'known-oblique',508,24.5,945,36,45,512,512)
(OUT/'manifest.json').write_text(json.dumps(dict(status='PENDING_ACTUAL_SOLID_AND_INTEGRATED_CONTEXT_REVIEW',rows=rows,limits=['Only Tree04 retained crown/wood plus candidate; unrelated neighbors excluded.','Closed new owner/receiver and retained source cards remain distinct topology; attachment must be judged rather than assumed.','Receiver boundary follows actual reconstructed surface projection; CPU material/depth gaps remain disclosed in separate audit. No source fidelity pass.','Solid views deliberately replace all materials for geometry diagnosis.']),indent=2)+'\n')

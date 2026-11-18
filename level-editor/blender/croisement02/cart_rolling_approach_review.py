"""Render the private rolling hypothesis from its exact GLB payload."""
import argparse, hashlib, json, math, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire, release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/south-cart/rolling-approach-ground-v3'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
 manifest=json.loads((BASE/'manifest.json').read_text());assert sha(BASE/'candidate.glb')==manifest['model_sha256'];assert json.loads((BASE/'cpu-playback.json').read_text())['resetIdentity']
 acquire(directory=args.pool)
 try:
  import bpy
  from mathutils import Vector
  from PIL import Image
  assert sha(BASE/'candidate.glb')==manifest['model_sha256'];dest=BASE/'review-v1';dest.mkdir(exist_ok=False)
  bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25
  bpy.ops.import_scene.gltf(filepath=str(BASE/'candidate.glb'));meshes=[o for o in scene.objects if o.type=='MESH'];assert len(meshes)==29
  scene.frame_start=0;scene.frame_end=61;scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.view_settings.view_transform='Standard';scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.render.resolution_x=scene.render.resolution_y=384
  world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.4,.45,.55,1)
  gray=bpy.data.materials.new('Private solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.45,.47,.5,1);scene.view_layers[0].material_override=gray
  camera=bpy.data.cameras.new('Native-first camera');camera.type='ORTHO';camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam
  vertices=[]
  for tick in (0,61):
   scene.frame_set(tick);bpy.context.view_layer.update();vertices.extend(o.matrix_world@Vector(p)for o in meshes for p in o.bound_box)
  lo=Vector(tuple(min(p[i]for p in vertices)for i in range(3)));hi=Vector(tuple(max(p[i]for p in vertices)for i in range(3)));center=(lo+hi)/2;camera.ortho_scale=(hi-lo).length*1.15
  sheet=Image.new('RGB',(1536,768),(15,25,43));phases=Image.new('RGB',(1152,384),(15,25,43))
  for i in range(8):
   angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+direction*3000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();scene.frame_set(31);scene.render.filepath=str(dest/f'solid-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);sheet.paste(im,((i%4)*384,(i//4)*384),im)
   if i==0:
    for k,tick in enumerate((0,31,61)):
     scene.frame_set(tick);scene.render.filepath=str(dest/f'native-tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);phases.paste(im,(k*384,0),im)
  sheet.save(dest/'solid-eight.png');phases.save(dest/'native-three-phases.png');scene.frame_set(0);scene.view_layers[0].material_override=None;bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True)
  (dest/'manifest.json').write_text(json.dumps(dict(status='Private rolling approach review; terrain/contact unresolved',source_model_sha256=manifest['model_sha256'],editable_sha256=sha(dest/'model.blend'),source_camera_first=True,mesh_count=len(meshes),ticks=[0,31,61],limits=manifest['limits']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

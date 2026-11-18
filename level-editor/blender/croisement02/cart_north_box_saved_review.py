"""Render the saved scoped north-box candidate with native camera first."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);dest=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/box-geometry-candidate-v1';m=json.loads((dest/'manifest.json').read_text());assert hashlib.sha256((dest/'candidate.glb').read_bytes()).hexdigest()==m['model_sha256'];acquire(directory=args.pool)
 try:
  import bpy
  from mathutils import Vector
  from PIL import Image
  bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(dest/'candidate.glb'));scene=bpy.context.scene;meshes=[o for o in scene.objects if o.type=='MESH'];box=next(o for o in meshes if o.name=='Detached finite box');scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=scene.render.resolution_y=320;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';scene.world=bpy.data.worlds.new('Review world');scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.24,.3,.4,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.8
  light=bpy.data.lights.new('Review sun','SUN');light.energy=2;lamp=bpy.data.objects.new('Review sun',light);scene.collection.objects.link(lamp);lamp.rotation_euler=(.4,-.5,-.3)
  data=bpy.data.cameras.new('Original camera first');data.type='ORTHO';data.clip_end=10000;cam=bpy.data.objects.new(data.name,data);scene.collection.objects.link(cam);scene.camera=cam
  points=[box.matrix_world@Vector(p)for p in box.bound_box];lo=Vector(tuple(min(p[i]for p in points)for i in range(3)));hi=Vector(tuple(max(p[i]for p in points)for i in range(3)));center=(lo+hi)/2;data.ortho_scale=(hi-lo).length*1.25;sheet=Image.new('RGB',(1280,640),'#122337');views=[]
  for o in meshes:o.hide_render=o!=box
  for i in range(8):
   angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+direction*1000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(dest/f'solid-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);sheet.paste(im,((i%4)*320,(i//4)*320),im);views.append(dict(index=i,direction=list(direction)))
  sheet.save(dest/'solid-eight.png')
  for o in meshes:o.hide_render=False
  bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'candidate.blend'),compress=True);(dest/'saved-review.json').write_text(json.dumps(dict(model_sha256=m['model_sha256'],editable_sha256=hashlib.sha256((dest/'candidate.blend').read_bytes()).hexdigest(),views=views,limits=['Box geometry only; native camera top-left. Neutral appearance not approved or projected.','Other20parts retained but excluded from box orbit framing; world-axis separation checked separately.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

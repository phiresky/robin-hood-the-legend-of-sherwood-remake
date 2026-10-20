"""Render saved box materials including inferred underside and export its complete retained cart."""
import argparse,hashlib,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/box-texture-bake-v5';r=json.loads((base/'bake.json').read_text());assert hashlib.sha256((base/'candidate.blend').read_bytes()).hexdigest()==r['model_sha256'];out=base/'saved-review-v1';out.mkdir(exist_ok=False);acquire(directory=a.pool)
 try:
  import bpy
  from PIL import Image
  from mathutils import Vector
  bpy.ops.wm.open_mainfile(filepath=str(base/'candidate.blend'));scene=bpy.context.scene;box=scene.objects['Detached finite box'];points=[box.matrix_world@Vector(p)for p in box.bound_box];lo=Vector(tuple(min(p[i]for p in points)for i in range(3)));hi=Vector(tuple(max(p[i]for p in points)for i in range(3)));center=(lo+hi)/2;scene.camera.data.ortho_scale=(hi-lo).length*1.25;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.view_layers[0].material_override=None;sheet=Image.new('RGB',(1024,512),'#122337');views=[]
  for i in range(9):
   if i<8:
    angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))))
   else:direction=Vector((.6,-.6,-1)).normalized()
   scene.camera.location=center+direction*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(out/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);bg.convert('RGB').save(out/f'view-{i}-navy.png')
   if i<8:sheet.paste(bg.convert('RGB'),(i%4*256,i//4*256))
   views.append(dict(index=i,sha256=hashlib.sha256((out/f'view-{i}.png').read_bytes()).hexdigest()))
  sheet.save(out/'eight.png');bpy.ops.object.select_all(action='DESELECT')
  for o in scene.objects:
   if o.type=='MESH':o.hide_set(False);o.select_set(True)
  bpy.context.view_layer.objects.active=box;bpy.ops.export_scene.gltf(filepath=str(base/'candidate.glb'),export_format='GLB',use_selection=True,export_extras=True,export_animations=False,export_cameras=False,export_lights=False)
  (out/'report.json').write_text(json.dumps(dict(status='SAVED_NINE_VIEWS_RENDERED_VISUAL_REVIEW_PENDING',model_sha256=r['model_sha256'],glb_sha256=hashlib.sha256((base/'candidate.glb').read_bytes()).hexdigest(),views=views,limits=['View8 is supplementary underside; original game camera remains view0 top-left.','Appearance candidate only; no full-cart motion or canonical integration.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

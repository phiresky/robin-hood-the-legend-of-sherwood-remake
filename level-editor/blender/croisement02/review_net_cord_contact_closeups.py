"""Save and reopen early-cord candidates before focused native/oblique review."""
import bpy, sys, math, json, hashlib, shutil
from pathlib import Path
from mathutils import Vector
from PIL import Image, ImageDraw
B=Path(sys.argv[sys.argv.index('--')+1]).resolve()
sys.path.insert(0,str(B.parents[4]/'level-editor/refinement'))
from render_slots import acquire,release
out=B/'motion-candidate-v67/contact-closeups-v1';assert not out.exists()
assert shutil.disk_usage(B).free>10*1024**3
paths={'v65':B/'motion-candidate-v65/transition/piege01e.glb','v67':B/'motion-candidate-v67/piege01e.glb'}
pins={k:hashlib.sha256(p.read_bytes()).hexdigest()for k,p in paths.items()}
acquire()
try:
 out.mkdir();records=[]
 for key in pins:
  p=paths[key];assert hashlib.sha256(p.read_bytes()).hexdigest()==pins[key]
  bpy.ops.wm.read_factory_settings(use_empty=True);s=bpy.context.scene;s.render.fps=25;s.render.fps_base=1;bpy.ops.import_scene.gltf(filepath=str(p))
  s.render.engine='CYCLES';s.cycles.samples=8;s.cycles.use_denoising=False;s.render.resolution_x=s.render.resolution_y=320;s.render.resolution_percentage=100;s.render.film_transparent=True;s.render.image_settings.file_format='PNG';s.render.image_settings.color_mode='RGBA';s.view_settings.view_transform='Standard'
  s.world=bpy.data.worlds.new('Review world');s.world.use_nodes=True;s.world.node_tree.nodes['Background'].inputs[0].default_value=(.25,.25,.25,1)
  mat=bpy.data.materials.new('Neutral shape review');mat.use_nodes=True;mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.56,.57,.6,1);s.view_layers[0].material_override=mat
  for name,pos,power in [('Key',(3,-4,6),3),('Fill',(-4,-1,4),1)]:
   light=bpy.data.lights.new(name,'SUN');ob=bpy.data.objects.new(name,light);s.collection.objects.link(ob);ob.rotation_euler=Vector(pos).to_track_quat('Z','Y').to_euler();light.energy=power
  cam=bpy.data.objects.new('Camera',bpy.data.cameras.new('Camera'));s.collection.objects.link(cam);s.camera=cam;cam.data.type='ORTHO';cam.data.clip_end=10000
  blend=out/f'{key}.blend';bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(blend),compress=True);bpy.ops.wm.open_mainfile(filepath=str(blend));s=bpy.context.scene
  sheet=Image.new('RGB',(1280,320),(17,36,62));draw=ImageDraw.Draw(sheet)
  for col,(tick,angle) in enumerate([(.5,0),(.75,0),(.5,math.pi/2),(.75,math.pi/2)]):
   s.frame_set(int(tick),subframe=tick%1);bpy.context.view_layer.update();center=Vector((1360.0-1324.4644165039062,-1952.0+1974.2298583984375,66.0-118.47415924072266))
   d=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));s.camera.data.ortho_scale=12;s.camera.location=center+d*1000;s.camera.rotation_euler=(center-s.camera.location).to_track_quat('-Z','Y').to_euler();path=out/f'{key}-tick{tick}-view{col}.png';s.render.filepath=str(path);bpy.ops.render.render(write_still=True);im=Image.open(path).convert('RGBA');sheet.paste(im,(320*col,0),im);draw.text((col*320+4,4),f'tick {tick} / '+('original camera'if angle==0 else'oblique'),fill='white')
  sheet.save(out/f'{key}-sheet.png');records.append(dict(key=key,model_sha256=pins[key],saved_blend_sha256=hashlib.sha256(blend.read_bytes()).hexdigest(),views=4))
 (out/'receipt.json').write_text(json.dumps(dict(status='MATCHED_FRACTIONAL_CORD_CLOSEUPS_ONLY',records=records,limitations=['Neutral geometry only; native material reprojection pending.','Four focused views do not substitute for final eight-view approval.']),indent=2)+'\n')
finally:release()

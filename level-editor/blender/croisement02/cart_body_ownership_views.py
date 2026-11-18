"""Review terminal body ownership from the native camera and overhead."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'body-ownership-views-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'box-texture-bake-v8/candidate-ready.blend'));scene=bpy.context.scene;objects=[o for o in scene.objects if o.type=='MESH'];anchor=json.loads((B/'box-geometry-candidate-v1/manifest.json').read_text())['position'];offset=Vector((anchor[0],-anchor[2],anchor[1]));s=math.sin(math.radians(35));c=math.cos(math.radians(35));target=Vector((1320,-295/s,0))-offset;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=256;sheet=Image.new('RGB',(1024,512),'#122337');scopes=[('full',None),('bed',['Broken notched bed']),('panel',['Jagged standing front panel']),('side',['Retained cabin side behind drapes']),('foretimbers',['diagonal-front-plank','inner-broken-brace','left-jagged-shaft','raised-foretimber','rear-facing-splinter','upper-broken-shaft'])]
 for i,(label,names)in enumerate(scopes):
  for obj in objects:obj.hide_render=names is not None and obj.name not in names
  scene.camera.location=target+Vector((0,-c,s))*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);out=bg.convert('RGB');ImageDraw.Draw(out).text((3,3),label,fill='white');sheet.paste(out,(i%4*256,i//4*256))
 for obj in objects:obj.hide_render=obj.name not in ['Broken notched bed','Jagged standing front panel','Retained cabin side behind drapes','diagonal-front-plank','inner-broken-brace','left-jagged-shaft','raised-foretimber','rear-facing-splinter','upper-broken-shaft']
 target=Vector((1310,-560,20))-offset;scene.camera.location=target+Vector((0,0,1000));scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/'body-overhead.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),(256,256));sheet.save(O/'ownership-sheet.png')
finally:release()

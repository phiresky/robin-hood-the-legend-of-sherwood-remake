"""Render complete context for the scoped front endpoint contact correction."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/front-endpoint-contact-review-v1';acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'candidate.blend'));scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=360;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=330;target=Vector((1337,-601,54));s=math.sin(math.radians(35));c=math.cos(math.radians(35));sheet=Image.new('RGB',(1440,720),'#122337')
 for i in range(8):
  angle=i*math.pi/4;direction=Vector((math.sin(angle)*c,-math.cos(angle)*c,s));scene.camera.location=target+direction*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(B/f'wide-view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(i),fill='white');sheet.paste(im,((i%4)*360,(i//4)*360))
 sheet.save(B/'wide-eight.png')
finally:release()

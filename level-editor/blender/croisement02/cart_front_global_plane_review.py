"""Inspect saved source-fitted wheel poses against untouched source crops and placed stumps."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-global-plane-running-gear-v1/review';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-global-plane-running-gear-v1/candidate.blend'));scene=bpy.context.scene;s=math.sin(math.radians(35));c=math.cos(math.radians(35));names=['Wheel rim 0 1','Wheel hub and spokes 0 1','Front axle / near retained segment'];before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));new=set(scene.objects)-before;doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps')
 for obj in new:
  if obj.parent not in new:obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 for obj in scene.objects:
  if obj.type=='MESH':obj.hide_render=obj.name not in names and obj not in new
 scene.render.engine='BLENDER_EEVEE';scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=80;target=Vector((1320,-335/s,0));contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());element=next(x for x in contract['native']['elements']if x['id']=='target17');sheet=Image.new('RGB',(1024,768),'#122337')
 for column,tick in enumerate([80,81,82,83]):
  frame=element['frames'][tick];origin=[element['display_position'][i]+frame['offset'][i]for i in range(2)];source=Image.open(ROOT/'level-editor/library'/frame['path']).convert('RGBA');crop=Image.new('RGBA',(80,80),'#122337');crop.alpha_composite(source,(origin[0]-1280,origin[1]-295));crop=crop.resize((256,256),Image.Resampling.NEAREST).convert('RGB');ImageDraw.Draw(crop).text((5,5),f'{tick} original source',fill='white');sheet.paste(crop,(256*column,0));scene.frame_set(tick+1);bpy.context.view_layer.update()
  for row,ray in enumerate([Vector((0,-c,s)),Vector((c,0,s))],1):
   scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'tick-{tick}-view-{row-1}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);bg=bg.convert('RGB');ImageDraw.Draw(bg).text((5,5),f'{tick} '+('native model + stump'if row==1 else'side model + stump'),fill='white');sheet.paste(bg,(column*256,row*256))
 sheet.save(O/'source-native-side.png')
finally:release()

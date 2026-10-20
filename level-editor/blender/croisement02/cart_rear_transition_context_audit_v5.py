"""Check private rear transition against placed stumps and original camera source crops."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rear-wheel-rigid-transition-v5/context-audit';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(O.parent/'candidate.blend'));scene=bpy.context.scene;parts=[o for o in scene.objects if o.type=='MESH'and not o.hide_render];before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));new=set(scene.objects)-before;stumps=[o for o in new if o.type=='MESH'];doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps');s=math.sin(math.radians(35));c=math.cos(math.radians(35))
 for o in new:
  if o.parent not in new:o.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 bpy.context.view_layer.update()
 def tree(o):return BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])
 fixed=[(o.name,tree(o))for o in stumps];records=[]
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();pairs={o.name+' / '+name:len(tree(o).overlap(bvh))for o in parts for name,bvh in fixed};records.append({'tick':tick,'surface_intersections':pairs})
 j=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in j['native']['elements']if e['id']=='target17');sheet=Image.new('RGB',(1200,480),'#122337');scene.render.resolution_x=scene.render.resolution_y=120;scene.render.resolution_percentage=100;scene.camera.data.ortho_scale=120;scene.render.film_transparent=True;ray=Vector((0,-c,s));poses=json.loads((O.parent/'report.json').read_text())['records']
 for i,tick in enumerate([60,63,66,72,99]):
  scene.frame_set(tick+1);xy=poses[tick-60]['source_center'];left=round(xy[0])-60;top=round(xy[1])-60;target=Vector((left+60,-(top+60)/s,0));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'model-{tick}.png');bpy.ops.render.render(write_still=True);model=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',model.size,'#122337');bg.alpha_composite(model);f=e['frames'][tick];source=Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA');raw=Image.new('RGBA',(120,120),'#122337');raw.alpha_composite(source,(int(e['display_position'][0]+f['offset'][0]-left),int(e['display_position'][1]+f['offset'][1]-top)));sheet.paste(raw.resize((240,240),Image.Resampling.NEAREST).convert('RGB'),(i*240,0));sheet.paste(bg.resize((240,240),Image.Resampling.NEAREST).convert('RGB'),(i*240,240));ImageDraw.Draw(sheet).text((i*240+3,3),str(tick),fill='white')
 sheet.save(O/'source-top-model-bottom.png');(O/'report.json').write_text(json.dumps({'records':records,'limits':['Recorded surface intersections with transferred stumps at40integer poses; body, axles, terrain and continuous interpolation not included.','Top source includes cart body; bottom isolates rear wheel with current stump, source artwork absent elsewhere.','Coarse path/tilt/spoke phase is a candidate, not final source proof.']},indent=2)+'\n')
finally:release()

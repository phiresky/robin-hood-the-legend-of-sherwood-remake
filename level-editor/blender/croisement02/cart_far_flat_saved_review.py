"""Review saved stable hidden wheel poses and prove separated physical bounds."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'far-wheel-flat-rest-refinement-v2/saved-review-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(O.parent/'candidate.blend'));scene=bpy.context.scene;visible=[o for o in scene.objects if o.type=='MESH'and not o.hide_render];groups={a:[scene.objects[f'Wheel {n} {a} -1']for n in['rim','hub and spokes']]for a in[0,76]};far=[o for group in groups.values()for o in group];other=[o for o in visible if o not in far]
 def bounds(objects):
  v=np.array([list(o.matrix_world@p.co)for o in objects for p in o.data.vertices]);return v.min(0),v.max(0)
 boxes={a:bounds(objects)for a,objects in groups.items()};rows=[]
 for a,(lo,hi)in boxes.items():
  gaps={}
  for o in other:
   ol,oh=bounds([o]);gaps[o.name]=float(np.maximum(lo-oh,ol-hi).max())
  rows.append({'axle':a,'world_bounds':[lo.tolist(),hi.tolist()],'minimum_axis_separation_by_context_mesh':gaps,'all_context_bounds_disjoint':all(v>0 for v in gaps.values())})
 l0,h0=boxes[0];l1,h1=boxes[76];mutual=float(np.maximum(l0-h1,l1-h0).max());scene.render.resolution_x=scene.render.resolution_y=300;scene.render.resolution_percentage=100;scene.camera.data.ortho_scale=300;scene.render.film_transparent=True;s=math.sin(math.radians(35));c=math.cos(math.radians(35));target=Vector((1335,-550,35));sheet=Image.new('RGB',(1200,600),'#122337')
 for i in range(8):
  ray=Vector((math.sin(i*math.tau/8)*c,-math.cos(i*math.tau/8)*c,s));scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(i),fill='white');sheet.paste(im,(i%4*300,i//4*300))
 sheet.save(O/'eight.png');(O/'report.json').write_text(json.dumps({'status':'PRIVATE_SAVED_HIDDEN_REST_REVIEW','groups':rows,'mutual_far_wheel_axis_separation':mutual,'containment_excluded_by_disjoint_bounds':all(r['all_context_bounds_disjoint']for r in rows)and mutual>0,'limits':['Flatgroundz0 only, wheel minz float error recorded; actualterrain not queried.','Two far wheels inferred to fall behind cabin; full transition remains pending.','Context still includes frozen near endpoint wheels; replace with final combined nearwheel paths separately.']},indent=2)+'\n')
finally:release()

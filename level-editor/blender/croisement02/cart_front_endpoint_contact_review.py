"""Review the minimal grounded wheel/stub correction against current stump and source."""
import argparse,json,sys,math,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-endpoint-contact-review-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'box-texture-bake-v8/candidate-ready.blend'));scene=bpy.context.scene;parts=[o for o in scene.objects if o.type=='MESH'];names=['Near upright wheel rim','Near upright wheel spokes and hub','Near axle retained stub'];anchor=Vector((1330,-471.828857421875,53.850616455078125));delta=Vector((-.75,1,0));bpy.context.view_layer.update();before={o.name:o.matrix_world.copy()for o in parts};sigs={o.name:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[[list(v.uv)for v in u.data]for u in o.data.uv_layers]),separators=(',',':')).encode()).hexdigest()for o in parts}
 for obj in parts:obj.matrix_world=Matrix.Translation(anchor+(delta if obj.name in names else Vector()))@before[obj.name];obj.hide_render=False
 bpy.context.view_layer.update();T=B/'root-stump-transfer-oct20-v1';before_set=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));added=set(scene.objects)-before_set;s=math.sin(math.radians(35));c=math.cos(math.radians(35));doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps')
 for obj in added:
  if obj.parent not in added:obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 bpy.context.view_layer.update()
 def tree(objs):
  vv=[];ff=[]
  for obj in objs:
   off=len(vv);vv.extend([obj.matrix_world@v.co for v in obj.data.vertices]);ff.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
  return BVHTree.FromPolygons(vv,ff)
 stumps=tree([o for o in added if o.type=='MESH']);collisions={name:len(tree([scene.objects[name]]).overlap(stumps))for name in names};sigafter={o.name:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[[list(v.uv)for v in u.data]for u in o.data.uv_layers]),separators=(',',':')).encode()).hexdigest()for o in parts};assert sigs==sigafter;unchanged={o.name:float(np.max(np.abs(np.array(o.matrix_world)-np.array(Matrix.Translation(anchor)@before[o.name]))))for o in parts if o.name not in names};bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);scene.render.resolution_x=scene.render.resolution_y=360;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=180;target=Vector((1320,-613,36));sheet=Image.new('RGB',(1440,720),'#122337')
 for i in range(8):
  angle=i*math.pi/4;direction=Vector((math.sin(angle)*c,-math.cos(angle)*c,s));scene.camera.location=target+direction*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);im=bg.convert('RGB');ImageDraw.Draw(im).text((3,3),str(i),fill='white');sheet.paste(im,((i%4)*360,(i//4)*360))
 sheet.save(O/'eight.png');report={'status':'PRIVATE_SOURCE_CONTACT_REVIEW','scope':names,'world_shift':list(delta),'native_pixel_shift':[-.75,-s],'all21_mesh_arrays_exact':True,'other18_world_matrices_delta':unchanged,'stump_intersections':collisions,'ground_minimum_z':min((scene.objects[n].matrix_world@v.co).z for n in names for v in scene.objects[n].data.vertices),'saved_coordinate_frame':'Source world Blender: v8 saved asset local plus manifest anchor once.','limits':['0.944px native silhouette displacement; needs source visual review and approval, not exact source silhouette claim.','Scope only three endpoint transforms. Four-wheel/axle transition and additional far bodies excluded.','Frozen box appearance card unchanged.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(collisions,unchanged)
finally:release()

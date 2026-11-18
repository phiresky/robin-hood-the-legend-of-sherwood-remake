"""Inspect retained bed fragments against the placed canonical stump."""
import argparse,json,math,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'bed-contact-v2';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10GiB free required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'bed-fracture-v4/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();pieces=[o for o in scene.objects if o.type=='MESH'and not o.hide_render];before=set(scene.objects);source=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/root-stump-transfer-oct20-v1/model.glb';bpy.ops.import_scene.gltf(filepath=str(source));added=[o for o in scene.objects if o not in before]
 for o in added:
  if o.parent not in added:o.location+=Vector((1326,-643,0))
 bpy.context.view_layer.update();stump=[o for o in added if o.type=='MESH'];trees={o.name:BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])for o in stump};rows=[]
 for o in pieces:
  world=[o.matrix_world@v.co for v in o.data.vertices];tree=BVHTree.FromPolygons(world,[list(f.vertices)for f in o.data.polygons]);hits={name:len(tree.overlap(t))for name,t in trees.items()};rows.append({'name':o.name,'minimum_z':min(v.z for v in world),'stump_triangle_intersections':hits,'intersection_total':sum(hits.values())})
 pair_rows=[]
 piece_trees={o.name:BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])for o in pieces}
 for i,o in enumerate(pieces):
  for other in pieces[i+1:]:
   count=len(piece_trees[o.name].overlap(piece_trees[other.name]))
   if count:pair_rows.append({'first':o.name,'second':other.name,'triangle_crossings':count})
 scene.render.resolution_x=scene.render.resolution_y=600;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=220;target=Vector((1300,-590,20));s=math.sin(math.radians(35));c=math.cos(math.radians(35))
 for name,ray in [('native',Vector((0,-c,s))),('overhead',Vector((0,-.01,1))),('reverse',Vector((0,c,s)))]:
  scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/f'{name}.png');bpy.ops.render.render(write_still=True)
 (O/'report.json').write_text(json.dumps({'rows':rows,'piece_pairs':pair_rows,'limits':['Triangle intersection detects surface crossing; full containment not tested.','Only terminal bed/deck and canonical stump; other body/running gear excluded.']},indent=2)+'\n')
finally:release()

"""Audit private full rear-wheel hypothesis against frozen placed stump geometry."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rear-wheel-stump-context-v1';O.mkdir(exist_ok=False);T=B/'root-stump-transfer-oct20-v1'
for name,row in json.loads((T/'receipt.json').read_text()).items():assert hashlib.sha256((T/name).read_bytes()).hexdigest()==row['sha256']
acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'rear-wheel-rigid-rest-v1/candidate.blend'));scene=bpy.context.scene;wheels=[o for o in scene.objects if o.type=='MESH' and not o.hide_render];before=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));imported=set(scene.objects)-before;roots=[o for o in imported if o.parent not in imported];stumps=[o for o in imported if o.type=='MESH'];doc=json.loads((T/'croisement02.rhlos-map.json').read_text());placement=next(x for x in doc['placements']if x['id']=='croisement02-logging-clearing-stumps');t=placement['transform'];s=math.sin(math.radians(35));c=math.cos(math.radians(35));offset=Vector((t['dx'],-t['dy']/s,t['dz']/c));assert t['rot_deg']==0
 # glTF importer converts Y-up export into Blender Z-up while preserving node hierarchy.
 for obj in roots:obj.location+=offset
 bpy.context.view_layer.update()
 def verts(o):return [o.matrix_world@v.co for v in o.data.vertices]
 def bounds(o):
  v=verts(o);return [[min(p[i]for p in v)for i in range(3)],[max(p[i]for p in v)for i in range(3)]]
 def bvh(o):return BVHTree.FromPolygons(verts(o),[list(f.vertices)for f in o.data.polygons],all_triangles=False)
 overlap={};nearest={}
 for wheel in wheels:
  for stump in stumps:
   key=wheel.name+' / '+stump.name;overlap[key]=len(bvh(wheel).overlap(bvh(stump)));nearest[key]=min(bvh(stump).find_nearest(v)[3]for v in verts(wheel))
 scene.render.resolution_x=512;scene.render.resolution_y=384;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.camera.data.ortho_scale=150
 target=Vector((1340,-615,20))
 for label,ray in [('native',Vector((0,-c,s))),('side',Vector((1,0,.45)).normalized()),('overhead',Vector((0,0,1)))]:
  scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(O/(label+'.png'));bpy.ops.render.render(write_still=True)
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 (O/'report.json').write_text(json.dumps({'placement':placement,'placement_world_blender':list(offset),'source_origin_scene':json.loads((T/'asset.json').read_text())['source_origin_scene'],'world_bounds':{o.name:bounds(o)for o in wheels+stumps},'triangle_surface_overlap_pair_counts':overlap,'wheel_vertex_min_distance_to_stump_surface':nearest,'limits':['Private rigid pose hypothesis; no complete transition or source angular phase proof.','Surface intersection and vertex distance do not alone prove absence of full containment.','Original wheel texture retained diagnostically; appearance not final.']},indent=2)+'\n')
finally:release()

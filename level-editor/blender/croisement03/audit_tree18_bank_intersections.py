"""Measure candidate tree/bank surface intersections without changing either model."""
import json,sys,hashlib
from pathlib import Path
import bpy
from mathutils import Matrix
from mathutils.bvhtree import BVHTree
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
model,bank,output,pool=map(Path,sys.argv[sys.argv.index('--')+1:])
assert not output.exists()
pins={str(p):hashlib.sha256(p.read_bytes()).hexdigest()for p in [model,bank]}
mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
assert mem['MemAvailable']>=10*1024**3
acquire(directory=pool)
try:
 for path,digest in pins.items():assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest,path
 admitted_mem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
 assert admitted_mem['MemAvailable']>=10*1024**3
 bpy.ops.wm.open_mainfile(filepath=str(bank.resolve()));bpy.context.view_layer.update()
 def bvh(obj,matrix=None):
  obj.data.calc_loop_triangles();matrix=matrix if matrix is not None else obj.matrix_world
  return BVHTree.FromPolygons([matrix@v.co for v in obj.data.vertices],[tuple(t.vertices)for t in obj.data.loop_triangles],all_triangles=True)
 bank_bvhs={name:bvh(bpy.data.objects[name],Matrix.Translation((-437,869,0))@bpy.data.objects[name].matrix_world)for name in [f'Candidate bank {i}'for i in [52,53,54]]}
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model.resolve()));bpy.context.view_layer.update()
 rows=[]
 for obj in bpy.context.scene.objects:
  if obj.type!='MESH' or not (obj.name.startswith('scenery-tree18-united-forks')or obj.name.startswith('Tree18 inferred crown support')or obj.name in ['building-033','building-034']):continue
  tree=bvh(obj)
  for name,other in bank_bvhs.items():
   hits=tree.overlap(other)
   if hits:rows.append({'tree_object':obj.name,'bank_object':name,'intersecting_triangle_pairs':len(hits),'first_pairs':hits[:16]})
 output.mkdir(parents=True);(output/'report.json').write_text(json.dumps({'status':'INTERSECTIONS_REQUIRE_REVIEW'if rows else'NO_WOOD_SURFACE_INTERSECTIONS','input_pins':pins,'intersections':rows,'limits':['Surface intersections only, not complete containment or alpha-aware leaf collisions.','Bank is provisional; counts do not identify which candidate should change.']},indent=2)+'\n');print(json.dumps(rows))
finally:release()

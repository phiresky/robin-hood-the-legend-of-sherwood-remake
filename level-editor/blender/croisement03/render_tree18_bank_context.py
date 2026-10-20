"""Render a saved tree against its staged bank, checking linked placement explicitly."""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
import bpy
from mathutils import Matrix

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
args=sys.argv[sys.argv.index('--')+1:]
model,bank,output,pool=map(Path,args)
renderer=Path(__file__).with_name('render_tree18_depth_review.py')
pins={str(p.resolve()):hashlib.sha256(p.read_bytes()).hexdigest()for p in [model,bank,renderer]}
assert not output.exists()
def verify():
 for path,digest in pins.items():assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==digest,path
 defmem={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines()}
 assert defmem['MemAvailable']>=10*1024**3
 assert shutil.disk_usage(output.parent).free>=10*1024**3
verify();acquire(directory=pool)
try:
 verify()
 bpy.ops.wm.open_mainfile(filepath=str(bank.resolve()))
 bpy.context.view_layer.update()
 names=[f'Candidate bank {i}'for i in [52,53,54]]
 expected={name:bpy.data.objects[name].matrix_world.copy()for name in names}
 def append_checked_context():
  scene=bpy.context.scene
  with bpy.data.libraries.load(str(bank.resolve()),link=False)as(src,dst):
   assert all(name in src.objects for name in names)
   dst.objects=names
  for obj in dst.objects:scene.collection.objects.link(obj)
  bpy.context.view_layer.update()
  records=[]
  offset=Matrix.Translation((-437,869,0))
  for obj in dst.objects:
   actual=obj.matrix_world.copy();reference=expected[obj.name]
   drift=max(abs(actual[i][j]-reference[i][j])for i in range(4)for j in range(4))
   assert drift<1e-7,(obj.name,drift)
   obj.matrix_world=offset@actual;obj.hide_render=False;obj.hide_viewport=False
   records.append({'object':obj.name,'source_world':list(map(list,reference)),'translation_to_tree_local':[-437,869,0],'linked_world_drift':drift})
  bpy.context.view_layer.update()
  (output/'context-placement.json').write_text(json.dumps({'pins':pins,'placements':records,'limits':['Staged bank geometry is context only and remains unapproved.','Native map-to-tree offset follows retained source-node translation in the tree GLB.','Source bank projection and source ownership are not completed by this context view.']},indent=2)+'\n')
 source=renderer.read_text()
 needle="s.render.engine='CYCLES'"
 assert source.count(needle)==1
 source=source.replace(needle,"append_checked_context()\n"+needle).replace('camdata.ortho_scale=620','camdata.ortho_scale=800')
 os.environ['TREE18_FOCUSED_ADMITTED']='1';os.environ['TREE18_ALL_VIEWS']='0'
 sys.argv=[str(renderer),'--',str(model),str(output)]
 exec(compile(source,str(renderer),'exec'),dict(globals()))
 verify()
finally:release()

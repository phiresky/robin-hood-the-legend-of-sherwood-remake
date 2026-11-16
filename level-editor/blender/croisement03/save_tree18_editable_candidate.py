"""Save an editable private candidate without altering imported animation or materials."""
import sys,json,hashlib
from pathlib import Path
import bpy
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
model,output,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);digest=hashlib.sha256(model.read_bytes()).hexdigest()
assert not output.exists()
def guard():
 assert hashlib.sha256(model.read_bytes()).hexdigest()==digest
 memory={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()}
 assert memory['MemAvailable']>=10*1024**3
 guard_disk=__import__('shutil').disk_usage(output.parent).free
 assert guard_disk>=10*1024**3
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model.resolve()));bpy.context.view_layer.update()
 assert bpy.data.actions,'Expected imported foliage animation actions'
 bpy.ops.file.pack_all();bpy.ops.wm.save_as_mainfile(filepath=str(output.resolve()))
 report={'input_glb_sha256':digest,'editable_blend_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'imported_actions':len(bpy.data.actions),'meshes':len(bpy.data.meshes),'images':len(bpy.data.images),'limits':['Editable import; model GLB remains the exact reviewed artifact.','No animation data deliberately cleared; glTF importer conversion is not a game integration proof.']}
 output.with_suffix('.json').write_text(json.dumps(report,indent=2)+'\n')
finally:release()

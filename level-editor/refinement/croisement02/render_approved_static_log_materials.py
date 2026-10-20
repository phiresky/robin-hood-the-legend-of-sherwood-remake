"""Review the saved source material with exactly the frozen input cameras."""
from pathlib import Path
import sys,json,argparse,hashlib
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';O=D/'approved-v46-texture-input-oct20-v1';p=argparse.ArgumentParser();p.add_argument('--shared-pool',type=Path,required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')];import render_slots
render_slots.acquire(directory=a.shared_pool)
try:
 import bpy
 from render_multiview_asset import render
 bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'));f=json.loads((O/'packet/views.json').read_text())
 for v in f['views']:v['crop']={'left':v['index']%4*384,'top':v['index']//4*384,'width':384,'height':384}
 (O/'actual-frames.json').write_text(json.dumps(f,indent=2)+'\n');render(O/'actual-frames.json',O/'actual',width=384)
 for obj in [o for o in bpy.data.objects if o.type=='MESH']:
  for face in obj.data.polygons:assert obj.data.materials[face.material_index].get('source_ownership_bake')
 (O/'stored-material-validation.json').write_text(json.dumps({'status':'PASS','stored_material_validation':'PASS','scope':'Every actual saved face binds its source-ownership material; all actual saved views rendered for visual inspection.','model_sha256':hashlib.sha256((O/'model.blend').read_bytes()).hexdigest()},indent=2)+'\n')
finally:render_slots.release()

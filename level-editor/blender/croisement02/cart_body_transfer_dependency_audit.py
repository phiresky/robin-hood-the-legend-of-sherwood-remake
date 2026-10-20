"""List image dependencies before a private body-only handoff."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';acquire(directory=a.pool)
try:
 import bpy
 rows=[]
 for path in ['shared-wheel-approach-v1/candidate.blend','box-texture-bake-v8/candidate-ready.blend','forward-platform-candidate-v2/candidate.blend','combined-early-breakup-v1/candidate.blend']:
  bpy.ops.wm.open_mainfile(filepath=str(B/path));rows.append({'model':path,'external_images':[{'name':im.name,'path':bpy.path.abspath(im.filepath),'source':im.source}for im in bpy.data.images if not im.packed_file and im.source=='FILE'],'linked_libraries':[bpy.path.abspath(lib.filepath)for lib in bpy.data.libraries]})
 (B/'body-transfer-dependency-audit.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(rows))
finally:release()

import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/axle-retained-rest-v2';acquire(directory=a.pool)
try:
 import bpy,numpy as np
 bpy.ops.wm.open_mainfile(filepath=str(B/'candidate.blend'));bpy.context.view_layer.update();d=json.loads((B/'report.json').read_text());rows=[]
 for name,expect in zip(d['saved_objects'],d['selected'].values()):
  obj=bpy.data.objects[name];arr=np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices]);rows.append({'name':name,'bounds':[arr.min(0).tolist(),arr.max(0).tolist()],'expected':expect['bounds'],'error':float(np.max(np.abs(np.array([arr.min(0),arr.max(0)])-expect['bounds'])))})
 print(json.dumps(rows));(B/'saved-bounds-audit.json').write_text(json.dumps(rows,indent=2)+'\n')
finally:release()

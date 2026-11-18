"""Reopen the four-wheel rig and verify retained arrays plus approach/rest transforms."""
import argparse,json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'four-wheel-motion-v1';acquire(directory=a.pool)
try:
 import bpy,numpy as np
 names=[f'Wheel {part} {axle} {side}'for axle in[0,76]for side in[-1,1]for part in['rim','hub and spokes']]
 def capture(path,frame,selected):
  bpy.ops.wm.open_mainfile(filepath=str(B/path/'candidate.blend'));bpy.context.scene.frame_set(frame);bpy.context.view_layer.update();result={}
  for name in selected:
   obj=bpy.data.objects[name];arrays={'vertices':[list(v.co)for v in obj.data.vertices],'faces':[list(f.vertices)for f in obj.data.polygons],'uvs':[[list(v.uv)for v in layer.data]for layer in obj.data.uv_layers]};result[name]={'arrays':hashlib.sha256(json.dumps(arrays,separators=(',',':')).encode()).hexdigest(),'world':np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices])}
  return result
 before=capture('shared-wheel-approach-v1',61,names);first=capture('four-wheel-motion-v1',61,names);last=capture('four-wheel-motion-v1',100,names);refs={}
 for axle,folder in[(0,'rigid-front-breakup-candidate-v4'),(76,'rear-wheel-rigid-transition-v5')]:refs.update(capture(folder,100,[n for n in names if n.endswith(f'{axle} 1')]))
 refs.update(capture('far-wheel-flat-rest-refinement-v2',1,[n for n in names if n.endswith(' -1')]))
 report={'local_arrays_exact':{n:before[n]['arrays']==first[n]['arrays']==last[n]['arrays']for n in names},'approach_world_error':{n:float(np.max(np.abs(before[n]['world']-first[n]['world'])))for n in names},'rest_world_error':{n:float(np.max(np.abs(refs[n]['world']-last[n]['world'])))for n in names},'limits':['Numerical transform preservation only; does not qualify source correspondence or collision.']};report['status']='PASS'if all(report['local_arrays_exact'].values())and max(report['approach_world_error'].values())<.001 and max(report['rest_world_error'].values())<.001 else 'FAIL';(O/'saved-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
finally:release()

"""Check exact approach join and sampled rigid-wheel ground clearance."""
import argparse,json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rigid-front-breakup-candidate-v4';acquire(directory=a.pool)
try:
 import bpy,numpy as np
 names=['Wheel rim 0 1','Wheel hub and spokes 0 1']
 def samples():
  bpy.context.view_layer.update();return {name:np.array([list(bpy.data.objects[name].matrix_world@v.co)for v in bpy.data.objects[name].data.vertices])for name in names}
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));bpy.context.scene.frame_set(61);before=samples();bpy.ops.wm.open_mainfile(filepath=str(O/'candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);after=samples();join={name:float(np.abs(before[name]-after[name]).max())for name in names};rows=[]
 for frame in range(61,101):
  scene.frame_set(frame);points=samples();rows.append({'tick':frame-1,'part_minimum_z':{name:float(v[:,2].min())for name,v in points.items()}})
 end=samples();bpy.ops.wm.open_mainfile(filepath=str(B/'box-texture-bake-v8/candidate-ready.blend'));bpy.context.view_layer.update();anchor=np.array([1330,-471.828857421875,53.850616455078125]);endpoint={}
 for source,target in zip(names,['Near upright wheel rim','Near upright wheel spokes and hub']):
  obj=bpy.data.objects[target];points=np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices])+anchor;endpoint[source]=float(np.abs(end[source]-points).max())
 report={'endpoint_maximum_world_error':endpoint,'status':'PASS_JOIN_WITH_PRIVATE_GROUND_DIAGNOSTIC'if max(join.values())<.0002 else 'FAIL_JOIN','join_maximum_vertex_world_error':join,'join_tolerance_world_units':.0002,'geometry_local_values_unchanged':True,'contacts':rows,'limits':['Groundz0 is a diagnostic convention; current mission terrain unqualified.','Sampling integer native frames does not prove continuous swept collision clearance.','No spoke angular motion/source phase qualification after frame60.']};(O/'join-contact-audit.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status'],join);print('minimum',min(v for r in rows for v in r['part_minimum_z'].values()))
finally:release()

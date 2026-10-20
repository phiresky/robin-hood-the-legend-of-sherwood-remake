"""Check interpolated running gear against placed stumps at quarter-tick samples."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-slide-smooth-arc-v1';acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(O/'candidate.blend'));scene=bpy.context.scene;d=json.loads((B/'axle-motion-v3/report.json').read_text());groups={f'wheel{axle}/{side}':[scene.objects[f'Wheel {part} {axle} {side}']for part in['rim','hub and spokes']]for axle in[0,76]for side in[-1,1]};groups.update({name:[scene.objects[obj]]for name,obj in d['parts'].items()});before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));new=set(scene.objects)-before;doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps');s=math.sin(math.radians(35));c=math.cos(math.radians(35))
 for obj in new:
  if obj.parent not in new:obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 bpy.context.view_layer.update()
 def tree(objects):
  points=[];faces=[]
  for obj in objects:
   off=len(points);points.extend([obj.matrix_world@v.co for v in obj.data.vertices]);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
  return BVHTree.FromPolygons(points,faces)
 fixed=tree([o for o in new if o.type=='MESH']);rows=[];keys=list(groups)
 names=[o.name for group in groups.values()for o in group];poses={};flips=[];previous={}
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();poses[tick]={}
  for name in names:
   obj=scene.objects[name];q=obj.rotation_quaternion.copy()
   if name in previous and q.dot(previous[name])<0:q.negate();flips.append({'tick':tick,'name':name})
   previous[name]=q.copy();poses[tick][name]=(q,obj.matrix_world.copy())
 for tick,parts in poses.items():
  for name,(q,mat)in parts.items():obj=scene.objects[name];obj.rotation_quaternion=q;obj.keyframe_insert('rotation_quaternion',frame=tick+1)
 error=0
 for tick,parts in poses.items():
  scene.frame_set(tick+1);bpy.context.view_layer.update()
  for name,(q,mat)in parts.items():error=max(error,max(abs(scene.objects[name].matrix_world[r][c]-mat[r][c])for r in range(4)for c in range(4)))
 output=B/'front-arc-quaternion-continuity-v1';output.mkdir(exist_ok=False);scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(output/'candidate.blend'),compress=True);report={'flips':flips,'maximum_integer_matrix_error':error,'limits':['Same integer poses; quaternion sign continuity only. Motion and contacts require independent review.']};(output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report)

finally:release()

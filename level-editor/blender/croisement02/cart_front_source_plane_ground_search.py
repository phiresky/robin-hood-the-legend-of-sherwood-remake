"""Compare the two source-equivalent depth branches with grounded current-stump context."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'front-source-plane-ground-search-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'front-assembly-stump-clearance-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();d=json.loads((B/'axle-motion-v3/report.json').read_text());names=['Wheel rim 0 1','Wheel hub and spokes 0 1',d['parts']['Front axle / near retained segment']];s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));stub=bpy.data.objects[names[-1]];stumps=[o for o in scene.objects if o.type=='MESH'and 'Logging Clearing Stumps'in o.name]
 def tree(objs):
  v=[];f=[]
  for o in objs:
   off=len(v);v.extend([o.matrix_world@x.co for x in o.data.vertices]);f.extend([[off+i for i in q.vertices]for q in o.data.polygons])
  return BVHTree.FromPolygons(v,f)
 sv=[];sf=[]
 for obj in stumps:
  off=len(sv);sv.extend([obj.matrix_world@v.co for v in obj.data.vertices]);sf.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 fixed=tree(stumps);bpy.ops.wm.open_mainfile(filepath=str(B/'axle-motion-v3/candidate.blend'));scene=bpy.context.scene;rows=[]
 snapshots={}
 for tick in [80,81]:
  scene.frame_set(tick+1);bpy.context.view_layer.update();snapshots[tick]={n:scene.objects[n].matrix_world.copy()for n in names}
 fit={x['tick']:x for x in json.loads((B/'rigid-front-breakup-candidate-v4/report.json').read_text())['records']}
 for tick,base in snapshots.items():
  row=fit[tick];current=Vector(row['chosen_normal_gltf']);current=Vector((current.x,-current.z,current.y));rim=scene.objects[names[0]];cloud=np.array([base[names[0]]@v.co for v in rim.data.vertices]);pivot=Vector((cloud.min(0)+cloud.max(0))/2)
  for branch,normal in enumerate(row['normal_options_gltf']):
   target=Vector((normal[0],-normal[2],normal[1]));rot=current.rotation_difference(target).to_matrix().to_4x4();transform=Matrix.Translation(pivot)@rot@Matrix.Translation(-pivot);points=[transform@base[n]@v.co for n in names[:2]for v in scene.objects[n].data.vertices];low=min(p.z for p in points);delta=Vector((row['source_center'][0]-pivot.x,0,0));projected=-pivot.y*s-pivot.z*c;delta.y=-(row['source_center'][1]-projected)/s;transform=Matrix.Translation(delta+ray*(-low/s))@transform
   for n in names:scene.objects[n].animation_data_clear();scene.objects[n].matrix_world=transform@base[n]
   bpy.context.view_layer.update();pairs={n:len(tree([scene.objects[n]]).overlap(fixed))for n in names};wheel_trees=[tree([scene.objects[n]])for n in names[:2]];minimum=None
   options=sorted([(float(x*x+(y*s)**2),float(x),float(y))for x in np.arange(-8,8.001,.5)for y in np.arange(-8,8.001,.5)])
   for cost,x,y in options:
    shifted=BVHTree.FromPolygons([v-Vector((x,y,0))for v in sv],sf)
    if all(not t.overlap(shifted)for t in wheel_trees):minimum={'world':[x,y,0],'native':[x,-y*s],'native_length':math.sqrt(cost)};break
   rows.append({'tick':tick,'branch':branch,'stump_intersections':pairs,'minimum_wheel_z':min((scene.objects[n].matrix_world@v.co).z for n in names[:2]for v in scene.objects[n].data.vertices),'normal_gltf':normal,'minimum_ground_translation':minimum})
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_UNBLENDED_SOURCE_FIT_TEST','branches':rows,'limits':['Both plane options use proper rigid rotations of unchanged geometry, fitted source centers and grounded rim. Spin phase is not independently recovered.','Actual contact/texture appearance and physical stability remain to review.']},indent=2)+'\n');print(json.dumps(rows))
finally:release()

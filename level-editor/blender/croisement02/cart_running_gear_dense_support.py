"""Preserve source key poses while adding inferred support and clearance between them."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'running-gear-dense-support-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'running-gear-centered-pivots-v1/candidate.blend'));scene=bpy.context.scene;s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));groups={f'Wheel pivot {axle} {side}':[f'Wheel {part} {axle} {side}'for part in['rim','hub and spokes']]for axle in[0,76]for side in[-1,1]};shaft='Front axle / near retained segment';parent_names=list(groups)+[scene.objects[n].parent.name for n in json.loads((B/'axle-motion-v3/report.json').read_text())['parts'].values()];before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));new=set(scene.objects)-before;doc=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in doc['placements']if p['id']=='croisement02-logging-clearing-stumps')
 for obj in new:
  if obj.parent not in new:obj.location+=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 bpy.context.view_layer.update()
 def tree(names,shift=Vector()):
  vertices=[];faces=[]
  for name in names:
   obj=scene.objects[name];off=len(vertices);vertices.extend([obj.matrix_world@v.co+shift for v in obj.data.vertices]);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
  return BVHTree.FromPolygons(vertices,faces)
 fixed=tree([o.name for o in new if o.type=='MESH']);poses={};records=[];steps=8
 for index in range(39*steps+1):
  tick=60+index/steps;scene.frame_set(int(tick)+1,subframe=tick-int(tick));bpy.context.view_layer.update();changes={}
  if index%steps:
   for parent,names in groups.items():
    low=min((scene.objects[n].matrix_world@v.co).z for n in names for v in scene.objects[n].data.vertices)
    if low<.001:
     delta=ray*((.002-low)/s);scene.objects[parent].location+=delta;changes[parent]=list(delta)
     if parent=='Wheel pivot 0 1':scene.objects[shaft].parent.location+=delta
   bpy.context.view_layer.update();near=groups['Wheel pivot 0 1']+[shaft];shift=None
   for step in range(21):
    candidate=Vector((-.1*step,0,0))
    if not tree(near,candidate).overlap(fixed):shift=candidate;break
   if shift is None:records.append({'tick':tick,'status':'NO_NEAR_CLEARANCE_WITHIN2','changes':changes})
   else:
    scene.objects['Wheel pivot 0 1'].location+=shift;scene.objects[shaft].parent.location+=shift;records.append({'tick':tick,'status':'CLEAR','changes':changes,'near_x_shift':shift.x})
  poses[tick]={n:(scene.objects[n].location.copy(),scene.objects[n].rotation_quaternion.copy(),scene.objects[n].scale.copy())for n in parent_names}
 previous={}
 for tick,parts in poses.items():
  for name,(loc,q,scale)in parts.items():
   if name in previous and q.dot(previous[name])<0:q.negate()
   previous[name]=q.copy();obj=scene.objects[name];obj.location=loc;obj.rotation_quaternion=q;obj.scale=scale;obj.keyframe_insert('location',frame=tick+1);obj.keyframe_insert('rotation_quaternion',frame=tick+1);obj.keyframe_insert('scale',frame=tick+1)
 for name in parent_names:
  for layer in scene.objects[name].animation_data.action.layers:
   for strip in layer.strips:
    for bag in strip.channelbags:
     for curve in bag.fcurves:
      for key in curve.keyframe_points:key.interpolation='LINEAR'
 scene.frame_set(61);bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True);(O/'report.json').write_text(json.dumps({'substeps':steps,'records':records,'limits':['Integer keys preserved. Fractional support inferred along camera ray; small x-clearance disclosed.','Needs finer independent terrain/stump/pair audit and source visual review; no continuous proof yet.']},indent=2)+'\n');print({'failures':[x for x in records if x['status']!='CLEAR'],'maximum_x_shift':max(abs(x.get('near_x_shift',0))for x in records)})
finally:release()

"""Refine far-rear hidden rest using native pixel rays, not vertex-only visibility."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'far-wheel-flat-rest-refinement-v2';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'far-wheel-flat-rest-v1/candidate.blend'));scene=bpy.context.scene;rear=[scene.objects[f'Wheel {n} 76 -1']for n in['rim','hub and spokes']];old=Vector((1340,-500,4.0002));points=[];faces=[];ov=[];of=[]
 for obj in scene.objects:
  if obj.type!='MESH'or obj.hide_render:continue
  vv=[obj.matrix_world@v.co for v in obj.data.vertices];targetp,targetf=(points,faces)if obj in rear else(ov,of);offset=len(targetp);targetp.extend(vv);targetf.extend([[offset+i for i in f.vertices]for f in obj.data.polygons])
 occluder=BVHTree.FromPolygons(ov,of);s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));records=[];candidates=[Vector((x,y,4.0002))for x in range(1322,1345,2)for y in range(-504,-483,2)];candidates.sort(key=lambda p:(p-Vector((1324,-502,4.0002))).length);best=None
 def visible(center,factor):
  vv=[p+center-old for p in points];tree=BVHTree.FromPolygons(vv,faces);xy=np.array([[p.x,-p.y*s-p.z*c]for p in vv]);lo=np.floor(xy.min(0)).astype(int)-1;hi=np.ceil(xy.max(0)).astype(int)+1;count=total=0
  for yy in range(lo[1]*factor,hi[1]*factor):
   for xx in range(lo[0]*factor,hi[0]*factor):
    x=(xx+.5)/factor;y=(yy+.5)/factor;origin=Vector((x,-y/s,0))+ray*1000;hit=tree.ray_cast(origin,-ray)
    if hit[0]is None:continue
    total+=1;occ=occluder.ray_cast(origin,-ray)
    if occ[0]is None or occ[3]>hit[3]+.0001:count+=1
  return tree,count,total
 for center in candidates:
  tree,count,total=visible(center,1);row={'center':list(center),'native_visible':count,'native_samples':total}
  if count==0:
   row['surface_intersections']=len(tree.overlap(occluder))
   if row['surface_intersections']==0:
    _,count2,total2=visible(center,2);row['two_x_visible']=count2;row['two_x_samples']=total2
    if count2==0:best=center;records.append(row);break
  records.append(row)
 if best is not None:
  for obj in rear:obj.location+=best-old
  bpy.context.view_layer.update();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_NATIVE_PIXEL_VERIFIED_REAR_REST'if best is not None else'NO_FULLY_HIDDEN_REST_FOUND','selected_center':list(best)if best is not None else None,'trials':records,'limits':['Retained rest inference only; no continuous source path or texture-phase qualification.','Occluders include retained far-front wheel, frozen wreck and current stump geometry.','Full containment and actualterrain remain to audit.']},indent=2)+'\n')
finally:release()

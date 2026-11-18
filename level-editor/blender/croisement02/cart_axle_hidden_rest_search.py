"""Search retained axle material positions behind the frozen wreck, with explicit inference."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-hidden-rest-search-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'axle-fracture-partition-v1/candidate.blend'));bpy.context.view_layer.update();source={}
 for name in ['Front axle / far remaining segment','Axle 76']:
  obj=bpy.data.objects[name];points=np.array([list(obj.matrix_world@v.co)for v in obj.data.vertices]);center=(points.min(0)+points.max(0))/2;source[name]=([Vector(v-center)for v in points],[list(f.vertices)for f in obj.data.polygons])
 bpy.ops.wm.open_mainfile(filepath=str(B/'far-wheel-flat-rest-refinement-v2/candidate.blend'));bpy.context.view_layer.update();vertices=[];faces=[];bounds=[]
 for obj in bpy.context.scene.objects:
  if obj.type!='MESH'or obj.hide_render:continue
  pts=[obj.matrix_world@v.co for v in obj.data.vertices];arr=np.array(pts);bounds.append((arr.min(0),arr.max(0)));off=len(vertices);vertices.extend(pts);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 tree=BVHTree.FromPolygons(vertices,faces);s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));axis=Vector((3**.5/2,-.5,0));results={}
 for name,(local,polys)in source.items():
  found=[]
  for degrees in [0,30,60,90,120,150]:
   target=Vector((math.cos(math.radians(degrees)),math.sin(math.radians(degrees)),0));rot=axis.rotation_difference(target);rotated=[rot@v for v in local];arr=np.array(rotated);z=-arr[:,2].min()+.0001;samples=rotated[::max(1,len(rotated)//120)]
   for x in range(1240,1381,10):
    for y in range(-550,-449,5):
     center=Vector((x,y,z));lo=arr.min(0)+np.array(center);hi=arr.max(0)+np.array(center)
     if any(not(np.any(hi<blo)or np.any(lo>bhi))for blo,bhi in bounds):continue
     hidden=True
     for v in samples:
      point=v+center;hit=tree.ray_cast(point+ray*1000,-ray)
      if hit[0]is None or hit[3]>999.999: hidden=False;break
     if not hidden:continue
     physical=[v+center for v in rotated];own=BVHTree.FromPolygons(physical,polys);aa=np.array(physical);xy=np.column_stack((aa[:,0],-aa[:,1]*s-aa[:,2]*c));low=np.floor(xy.min(0)).astype(int)-1;high=np.ceil(xy.max(0)).astype(int)+1;counts={}
     for factor in [1,2]:
      total=visible=0
      for yy in range(low[1]*factor,high[1]*factor):
       for xx in range(low[0]*factor,high[0]*factor):
        origin=Vector(((xx+.5)/factor,-((yy+.5)/factor)/s,0))+ray*1000;hit=own.ray_cast(origin,-ray)
        if hit[0]is None:continue
        total+=1;other=tree.ray_cast(origin,-ray)
        if other[0]is None or other[3]>hit[3]+.0001:visible+=1
      counts[str(factor)]={'samples':total,'visible':visible}
     if all(r['visible']==0 and r['samples']>0 for r in counts.values()):found.append({'center':list(center),'angle_degrees':degrees,'native':counts,'bounds':[lo.tolist(),hi.tolist()]})
     if len(found)>=8:break
    if len(found)>=8:break
   if len(found)>=8:break
  results[name]=found
 report={'status':'PRIVATE_HIDDEN_REST_SEARCH','candidates':results,'limits':['Each fragment independently checked against frozen wreck, stumps and retained far wheels; mutual axle collision not yet checked.','Bounds disjointness excludes containment and surface collision for each candidate.','Source-hidden positions are inferred; no fracture/trajectory/source phase proof.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({k:len(v)for k,v in results.items()})
finally:release()

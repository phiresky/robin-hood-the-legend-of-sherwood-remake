"""Search explicit hidden full-size far-wheel rest hypotheses without deleting bodies."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'far-wheel-rest-search-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-front-assembly-v3-supports/candidate.blend'));scene=bpy.context.scene;initial=set(scene.objects);geometry={};q=Vector((math.sqrt(3)/2,-.5,0)).rotation_difference(Vector((0,-1,0)))
 for axle,radius in[(0,19.72279719558539),(76,22)]:
  objects=[scene.objects[f'Wheel {name} {axle} -1']for name in['rim','hub and spokes']];vv=np.array([list(objects[0].matrix_world@v.co)for v in objects[0].data.vertices]);center=Vector((vv.min(0)+vv.max(0))/2);points=[];faces=[]
  for obj in objects:
   offset=len(points);points.extend([q@(obj.matrix_world@v.co-center)for v in obj.data.vertices]);faces.extend([list(offset+i for i in f.vertices)for f in obj.data.polygons])
  unique=np.unique(np.round(np.array(points),4),axis=0);samples=[Vector(p)for p in unique[::max(1,len(unique)//800)]];geometry[axle]=(radius,points,faces,samples)
 before=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(B/'box-texture-bake-v8/candidate.glb'));imported=set(scene.objects)-before;anchor=json.loads((B/'box-geometry-candidate-v1/manifest.json').read_text())['position'];translation=Vector((anchor[0],-anchor[2],anchor[1]))
 for obj in imported:
  if obj.parent not in imported:obj.location+=translation
 before=set(scene.objects);T=B/'root-stump-transfer-oct20-v1';bpy.ops.import_scene.gltf(filepath=str(T/'model.glb'));stumps=set(scene.objects)-before;d=json.loads((T/'croisement02.rhlos-map.json').read_text());t=next(p['transform']for p in d['placements']if p['id']=='croisement02-logging-clearing-stumps');s=math.sin(math.radians(35));c=math.cos(math.radians(35));offset=Vector((t['dx'],-t['dy']/s,t['dz']/c))
 for obj in stumps:
  if obj.parent not in stumps:obj.location+=offset
 bpy.context.view_layer.update();vertices=[];faces=[]
 for obj in imported|stumps:
  if obj.type!='MESH':continue
  off=len(vertices);vertices.extend([obj.matrix_world@v.co for v in obj.data.vertices]);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons])
 occluder=BVHTree.FromPolygons(vertices,faces);ray=Vector((0,-c,s));results={}
 for axle,(radius,points,wfaces,samples)in geometry.items():
  rows=[]
  for x in range(1280,1371,10):
   for y in range(-525,-474,10):
    center=Vector((x,y,radius));visible=sum(occluder.ray_cast(p+center+ray*.001,ray)[0]is None for p in samples);row={'center_world':[x,y,radius],'source_center':[x,-y*s-radius*c],'visible_vertex_samples':visible,'sample_count':len(samples)}
    if visible==0:row['surface_intersections']=len(BVHTree.FromPolygons([p+center for p in points],wfaces).overlap(occluder))
    rows.append(row)
  results[str(axle)]=sorted(rows,key=lambda r:(r['visible_vertex_samples'],r.get('surface_intersections',1e9)));print(axle,'hidden collision-free',sum(r.get('surface_intersections')==0 and r['visible_vertex_samples']==0 for r in rows),flush=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_FAR_WHEEL_REST_HYPOTHESES','wheel_geometry_unchanged':True,'results':results,'limits':['No source-visible evidence determines exact hidden rest position; candidates are explicitly inferred.','Vertex visibility samples are not full native-pixel raster proof; finalists need per-pixel and mutual-wheel collision checks.','Surface intersections alone do not detect complete containment; finalist disjoint-space audit required.','This searches upright full-size rest poses only, not transition paths or wheel/axle attachment.']},indent=2)+'\n')
finally:release()

"""Measure current placed terrain beneath the candidate running gear."""
import argparse,json,sys,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'current-terrain-support-v2';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector,Matrix
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(B/'root-terrain-transfer-oct20-v1/model.glb'));bpy.context.view_layer.update()
 for obj in list(bpy.context.scene.objects):
  if obj.parent is None:obj.matrix_world=Matrix.Rotation(-math.pi/2,4,'X')@obj.matrix_world
 bpy.context.view_layer.update();points=[];faces=[];parts=[]
 for obj in bpy.context.scene.objects:
  if obj.type!='MESH':continue
  vv=[obj.matrix_world@v.co for v in obj.data.vertices];off=len(points);points.extend(vv);faces.extend([[off+i for i in f.vertices]for f in obj.data.polygons]);arr=np.array(vv);parts.append({'name':obj.name,'bounds':[arr.min(0).tolist(),arr.max(0).tolist()]})
 terrain=BVHTree.FromPolygons(points,faces);grid=[]
 for x in range(1280,1381,10):
  for y in range(-650,-449,10):
   hit=terrain.ray_cast(Vector((x,y,500)),Vector((0,0,-1)));grid.append({'xy':[x,y],'z':hit[0].z if hit[0]is not None else None})
 rows=[]
 for folder in ['axle-motion-v3','front-assembly-stump-away-v1','front-assembly-stump-clearance-v1']:
  bpy.ops.wm.open_mainfile(filepath=str(B/folder/'candidate.blend'));bpy.context.scene.frame_set(100);bpy.context.view_layer.update();names=[n for n in ['Wheel rim 0 1','Wheel hub and spokes 0 1']if n in bpy.data.objects]
  for name in names:
   obj=bpy.data.objects[name];vv=[obj.matrix_world@v.co for v in obj.data.vertices];gaps=[];missing=0
   for v in vv:
    hit=terrain.ray_cast(Vector((v.x,v.y,500)),Vector((0,0,-1)))
    if hit[0]is None:missing+=1
    else:gaps.append(v.z-hit[0].z)
   rows.append({'candidate':folder,'part':name,'ground_samples':len(gaps),'missing_terrain_samples':missing,'minimum_terrain_gap':min(gaps)if gaps else None,'penetrating_vertices':sum(g<-.001 for g in gaps),'minimum_world_z':min(v.z for v in vv)})
 report={'status':'CURRENT_TERRAIN_GEOMETRY_SUPPORT_AUDIT','terrain_scene_contract':'Ground SceneAssets has no embedded map wrapper. Applied production viewport mapRoot -90degX (editor-viewport.ts1586,1685) after Blender import; stump GLB already embeds that wrapper and must not be rotated twice.','parts':parts,'ground_grid':grid,'endpoint_support':rows,'limits':['Vertical pervertex support query; source visibility, wheel-stump contact and terrain triangles between vertices separately qualified.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(rows);print('grid heights',sorted(set(r['z']for r in grid if r['z']is not None)))
finally:release()

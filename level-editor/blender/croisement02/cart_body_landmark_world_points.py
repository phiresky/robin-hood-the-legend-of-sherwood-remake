"""Resolve initial native feature rays onto their retained physical surfaces."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'body-landmark-world-points-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'shared-wheel-approach-v1/candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));points=json.loads((B/'source-landmarks-v2.json').read_text())['samples'][60]['points'];meshes=[o for o in scene.objects if o.type=='MESH'];trees={o.name:BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])for o in meshes};rows=[]
 for p in points:
  x,y=p['source_pixel'];origin=Vector((x+.5,-(y+.5)/s,0))+ray*1000;hits=[]
  for name,tree in trees.items():
   loc,normal,index,distance=tree.ray_cast(origin,-ray)
   if loc is not None:hits.append((distance,name,list(loc),index))
  hits.sort();rows.append({'name':p['name'],'source_pixel':p['source_pixel'],'hits':hits[:3]})
 (O/'report.json').write_text(json.dumps({'status':'INITIAL_NATIVE_FEATURE_FIRST_HITS','records':rows,'limits':['Physical triangle hit establishes coordinate binding, not persistent source feature identity after tearing.','Source sample centers use+.5; source tracker coordinates are pixel-index centers.']},indent=2)+'\n')
finally:release()

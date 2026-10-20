"""Separate intended hub contact from axle intersections with wheel rims."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-motion-v3';acquire(directory=a.pool)
try:
 import bpy
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(O/'candidate.blend'));scene=bpy.context.scene;d=json.loads((O/'report.json').read_text());pairs=[('Wheel rim 0 -1',d['parts']['Front axle / far remaining segment']),('Wheel rim 76 -1',d['parts']['Axle 76']),('Wheel rim 76 1',d['parts']['Axle 76'])];rows=[]
 def tree(name):
  obj=scene.objects[name];return BVHTree.FromPolygons([obj.matrix_world@v.co for v in obj.data.vertices],[list(f.vertices)for f in obj.data.polygons])
 for tick in range(60,100):
  scene.frame_set(tick+1);bpy.context.view_layer.update();rows.append({'tick':tick,'rim_intersections':{x+' / '+y:len(tree(x).overlap(tree(y)))for x,y in pairs}})
 (O/'axle-release-rim-audit.json').write_text(json.dumps({'records':rows,'limits':['Rim contact is forbidden; hub overlap alone does not prove correct bearing alignment or release motion.']},indent=2)+'\n');print([r for r in rows if any(r['rim_intersections'].values())])
finally:release()

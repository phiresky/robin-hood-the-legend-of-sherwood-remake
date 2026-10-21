"""Classify reported wheel/axle contacts using fixed local-space wheel surfaces."""
import argparse,json,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--candidate-dir',default='running-gear-dense-support-v1');p.add_argument('--sampled-name',default='substeps-16-contact-audit.json');p.add_argument('--output-name',default='running-gear-hub-audit-oct21-v1');a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/a.output_name;assert shutil.disk_usage(B).free>10*1024**3;O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/a.candidate_dir/'candidate.blend'));scene=bpy.context.scene;scene.frame_set(61);bpy.context.view_layer.update();axles=json.loads((B/'axle-motion-v3/report.json').read_text())['parts'];samples=json.loads((B/a.candidate_dir/a.sampled_name).read_text())['records'];wheels={};records=[]
 for axle in[0,76]:
  for side in[-1,1]:
   key=f'wheel{axle}/{side}';rim=scene.objects[f'Wheel rim {axle} {side}'];points0=np.array([v.co[:]for v in rim.data.vertices]);center=Vector((points0.min(0)+points0.max(0))/2);vertices=[];faces=[]
   for label in['rim','hub and spokes']:
    obj=scene.objects[f'Wheel {label} {axle} {side}'];transform=rim.matrix_world.inverted()@obj.matrix_world;points=[transform@v.co for v in obj.data.vertices];offset=len(vertices);vertices.extend(points)
    for face in obj.data.polygons:
     if label=='rim'or any((points[i]-center).length>6 for i in face.vertices):faces.append([offset+i for i in face.vertices])
   wheels[key]=(rim,BVHTree.FromPolygons(vertices,faces))
 for row in samples:
  if not row['non_hub_pair_intersections']:continue
  tick=row['tick'];scene.frame_set(int(tick)+1,subframe=tick-int(tick));bpy.context.view_layer.update()
  for key,(rim,forbidden)in wheels.items():
   for label,name in axles.items():
    pair=key+' / '+label
    if pair not in row['non_hub_pair_intersections']:continue
    obj=scene.objects[name];transform=rim.matrix_world.inverted()@obj.matrix_world;tree=BVHTree.FromPolygons([transform@v.co for v in obj.data.vertices],[list(f.vertices)for f in obj.data.polygons]);records.append({'tick':tick,'pair':pair,'reported_contacts':row['non_hub_pair_intersections'][pair],'outer_spoke_or_rim_contacts':len(tree.overlap(forbidden))})
 result={'records':records,'failures':[r for r in records if r['outer_spoke_or_rim_contacts']],'limits':['Radius6 hub exemption is explicit, not a universal nonintersection claim.','Front-axle split cap contacts require separate classification.','Only previously reported wheel/axle pairs checked; unchanged candidate625sample stump audit remains separate.']};(O/'report.json').write_text(json.dumps(result,indent=2)+'\n');print({'classified':len(records),'failures':result['failures']})
finally:release()

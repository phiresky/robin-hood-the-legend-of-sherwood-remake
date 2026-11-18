"""Check interpolated running gear against placed stumps at quarter-tick samples."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--candidate-dir',required=True);p.add_argument('--substeps',type=int,default=4);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/a.candidate_dir;assert O.resolve().is_relative_to(B.resolve());assert a.substeps>0;acquire(directory=a.pool)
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
 for index in range(39*a.substeps+1):
  tick=60+index/a.substeps
  scene.frame_set(int(tick)+1,subframe=tick-int(tick));bpy.context.view_layer.update();trees={k:tree(v)for k,v in groups.items()};stumps={k:len(v.overlap(fixed))for k,v in trees.items()};pairs={}
  for i,x in enumerate(keys):
   for y in keys[i+1:]:
    if set([x,y])==set(['wheel0/1','Front axle / near retained segment']):continue
    count=len(trees[x].overlap(trees[y]))
    if count:pairs[x+' / '+y]=count
  rows.append({'tick':tick,'stump_intersections':{k:v for k,v in stumps.items()if v},'non_hub_pair_intersections':pairs,'minimum_z':{k:min((o.matrix_world@v.co).z for o in objs for v in o.data.vertices)for k,objs in groups.items()}})
 report={'status':'PRIVATE_SAMPLED_RUNNING_GEAR_CONTACTS','records':rows,'limits':['Intended near front wheel/shaft hub contact excluded; all other pairs reported, including initial rear axle/wheel hub contacts.','No whole-body or actual-terrain or continuous swept collision proof.']};(O/f'substeps-{a.substeps}-contact-audit.json').write_text(json.dumps(report,indent=2)+'\n');print([(r['tick'],r['stump_intersections'],r['non_hub_pair_intersections'])for r in rows if r['stump_intersections']or r['non_hub_pair_intersections']])
finally:release()

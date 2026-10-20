"""Retain the four source bearing blocks and diagnose joint contact privately."""
import argparse,sys,json,hashlib,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True)
a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'bearing-joint-contact-v2';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10 GiB required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 hand=json.loads((B/'gear-contact-input-v1/body-gear-contact-handoff-v1.json').read_text())
 bpy.ops.wm.open_mainfile(filepath=str(B/'gear-contact-input-v1/candidate.blend'));bpy.context.scene.frame_set(100);bpy.context.view_layer.update()
 def vertices(o):return np.array([list(o.matrix_world@v.co)for v in o.data.vertices])
 gear={n:(vertices(bpy.data.objects[n]),[list(f.vertices)for f in bpy.data.objects[n].data.polygons])for n in hand['objects']}
 bpy.ops.wm.open_mainfile(filepath=str(B/'bed-depth-seated-v2/candidate.blend'));s=bpy.context.scene;s.frame_set(61);bpy.context.view_layer.update()
 blocks=[o for o in s.objects if o.type=='MESH'and o.name.startswith('Inferred axle bearing')]
 assert len(blocks)==4
 floors=[o for o in s.objects if o.name.startswith('Retained bed lane')]
 def signature(o):return hashlib.sha256(np.array([list(v.co)for v in o.data.vertices],dtype='<f4').tobytes()+repr([list(f.vertices)for f in o.data.polygons]).encode()).hexdigest()
 saved=[]
 for ob in blocks:
  vv=vertices(ob);top=vv[vv[:,2]>vv[:,2].max()-.01].mean(0)
  choices=[]
  for floor in floors:
   fv=vertices(floor);ft=BVHTree.FromPolygons([Vector(x)for x in fv],[list(f.vertices)for f in floor.data.polygons]);nearest=ft.find_nearest(Vector(top));d=nearest[3]
   choices.append((float(d),floor.name,floor.matrix_world.copy()))
  _,name,m=min(choices)
  saved.append((ob,ob.matrix_world.copy(),name,m,signature(ob),[x.name for x in ob.data.materials]))
 s.frame_set(100);bpy.context.view_layer.update();rows=[]
 for ob,initial,name,fm,sig,materials in saved:
  target=s.objects[name].matrix_world@fm.inverted()@initial
  ob.parent=None;ob.animation_data_clear();ob.matrix_world=target;ob.hide_render=False
  assert signature(ob)==sig and [x.name for x in ob.data.materials]==materials
  ob['retained_body_inventory']='Original bearing; provisional rigid attachment to '+name
  rows.append({'bearing':ob.name,'floor_fragment':name,'geometry_sha256':sig,'materials':materials,'initial_matrix':[list(r)for r in initial],'terminal_matrix':[list(r)for r in target]})
 bpy.context.view_layer.update()
 bodies=[o for o in s.objects if o.type=='MESH'and (o.name.startswith('Retained bed')or o.name.startswith('Forward ')or o in blocks)]
 trees={n:BVHTree.FromPolygons([Vector(x)for x in vv],faces)for n,(vv,faces)in gear.items()}
 contacts=[]
 for ob in bodies:
  vv=vertices(ob);tree=BVHTree.FromPolygons([Vector(x)for x in vv],[list(f.vertices)for f in ob.data.polygons])
  for name,gt in trees.items():
   hits=tree.overlap(gt)
   if hits:contacts.append({'body':ob.name,'gear':name,'triangle_crossing_pairs':len(hits)})
 for row in rows:
  vv=vertices(s.objects[row['bearing']]);row['world_bounds']=[vv.min(0).tolist(),vv.max(0).tolist()]
 bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'),compress=True)
 (O/'report.json').write_text(json.dumps({'status':'PRIVATE_JOINT_DIAGNOSTIC_NOT_REVIEW_READY','bearing_count':len(rows),'bearings':rows,'gear_count':len(gear),'crossings':contacts,'limitations':['Floor attachment uses nearest initial actual floor surface and needs physical review.','No motion continuity claim: terminal attachment only.','Triangle crossings do not establish containment or adequate physical support.','No gear mesh modified or integrated.']},indent=2)+'\n')
finally:release()

"""Probe source-projection-preserving axle clearance at failing fractional samples."""
import argparse,json,math,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'axle-fractional-release-probe-oct21-v1';assert shutil.disk_usage(B).free>10*1024**3;O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'running-gear-dense-support-v1/candidate.blend'));scene=bpy.context.scene;axles=json.loads((B/'axle-motion-v3/report.json').read_text())['parts'];fails=json.loads((B/'running-gear-hub-audit-oct21-v1/report.json').read_text())['failures'];requests=sorted(set((r['tick'],r['pair'].split(' / ',1)[1])for r in fails));ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));rows=[]
 for tick,label in requests:
  scene.frame_set(int(tick)+1,subframe=tick-int(tick));bpy.context.view_layer.update();wv=[];wf=[]
  for axle in[0,76]:
   for side in[-1,1]:
    rim=scene.objects[f'Wheel rim {axle} {side}'];local=np.array([v.co[:]for v in rim.data.vertices]);center=Vector((local.min(0)+local.max(0))/2)
    for part in['rim','hub and spokes']:
     obj=scene.objects[f'Wheel {part} {axle} {side}'];relative=rim.matrix_world.inverted()@obj.matrix_world;points=[relative@v.co for v in obj.data.vertices];off=len(wv);wv.extend([obj.matrix_world@v.co for v in obj.data.vertices]);wf.extend([[off+i for i in f.vertices]for f in obj.data.polygons if part=='rim'or any((points[i]-center).length>6 for i in f.vertices)])
  forbidden=BVHTree.FromPolygons(wv,wf);obj=scene.objects[axles[label]];points=[obj.matrix_world@v.co for v in obj.data.vertices];faces=[list(f.vertices)for f in obj.data.polygons];found=None
  for quarter in range(129):
   for sign in([1]if quarter==0 else[1,-1]):
    amount=sign*quarter/4;shift=ray*amount
    if min(v.z+shift.z for v in points)<-.001:continue
    if not BVHTree.FromPolygons([v+shift for v in points],faces).overlap(forbidden):found=amount;break
   if found is not None:break
  rows.append({'tick':tick,'part':label,'camera_ray_shift':found,'native_projection_delta':[0,0]if found is not None else None})
 result={'records':rows,'failures':[r for r in rows if r['camera_ray_shift']is None],'limits':['Diagnostic translations only, not an animation or accepted correction.','Checks all wheel rims and outer spokes and flat z=0 support only; actual stump, other axles, body and smooth path still need validation.','Retained integer poses and geometry are not changed.']};(O/'report.json').write_text(json.dumps(result,indent=2)+'\n');print(result)
finally:release()

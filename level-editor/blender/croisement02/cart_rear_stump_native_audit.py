"""Trace physical rear wheel visibility through frozen stump at native pixel centers."""
import argparse,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';O=B/'rear-wheel-stump-native-audit-v1';O.mkdir(exist_ok=False);acquire(directory=a.pool)
try:
 import bpy
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(B/'rear-wheel-stump-context-v1/candidate.blend'));objects=[o for o in bpy.context.scene.objects if o.type=='MESH' and not o.hide_render];trees=[]
 for obj in objects:trees.append((obj.name,BVHTree.FromPolygons([obj.matrix_world@v.co for v in obj.data.vertices],[list(f.vertices)for f in obj.data.polygons])))
 s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=Vector((0,-c,s));shown=[];hidden=[]
 for y in range(290,345):
  for x in range(1320,1390):
   origin=Vector((x+.5,-(y+.5)/s,0))+ray*1000;hits=[]
   for name,tree in trees:
    hit=tree.ray_cast(origin,-ray)
    if hit[0]is not None:hits.append((hit[3],name))
   if any(name.startswith('Wheel')for d,name in hits):
    hits.sort();(shown if hits[0][1].startswith('Wheel')else hidden).append([x,y])
 contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in contract['native']['elements']if e['id']=='target17');f=e['frames'][99];im=Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA');origin=[e['display_position'][i]+f['offset'][i]for i in range(2)];bg=Image.new('RGBA',(70,55),'#122337');bg.alpha_composite(im,(int(origin[0]-1320),int(origin[1]-290)));raw=bg.resize((560,440),Image.Resampling.NEAREST).convert('RGB');raw.save(O/'native99.png');overlay=raw.copy();d=ImageDraw.Draw(overlay)
 for points,color in [(hidden,'#ff77aa'),(shown,'#55ffff')]:
  for x,y in points:d.point(((x-1320)*8+4,(y-290)*8+4),fill=color)
 overlay.save(O/'visibility-overlay.png');(O/'report.json').write_text(json.dumps({'native_visible_wheel_sample_count':len(shown),'stump_occluded_wheel_sample_count':len(hidden),'native_visible_bounds':[[min(p[i]for p in shown)for i in range(2)],[max(p[i]for p in shown)for i in range(2)]],'visible_pixels':shown,'occluded_pixels':hidden,'limits':['Cyan samples physical wheel first hit, pink samples stump occlusion. Native image is not segmented by wheel role.','Depth behind stump validated; match of plane, center, spoke phase and final source texture still requires refinement.']},indent=2)+'\n')
finally:release()

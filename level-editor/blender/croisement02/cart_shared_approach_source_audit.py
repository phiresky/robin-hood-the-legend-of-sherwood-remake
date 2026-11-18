"""Native-frame contour diagnostics for the private rigid approach candidate."""
import argparse,sys,json,hashlib,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';src=base/'shared-wheel-approach-v1';out=base/'shared-wheel-source-audit-v1';out.mkdir(exist_ok=False);m=json.loads((src/'manifest.json').read_text());assert hashlib.sha256((src/'candidate.blend').read_bytes()).hexdigest()==m['model_sha256'];acquire(directory=a.pool)
try:
 import bpy
 from PIL import Image,ImageDraw
 bpy.ops.wm.open_mainfile(filepath=str(src/'candidate.blend'));scene=bpy.context.scene;s=math.sin(math.radians(35));c=math.cos(math.radians(35));contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(x for x in contract['native']['elements']if x['id']=='target17');records=[];sheets={}
 for tick in range(61):
  scene.frame_set(tick+1);bpy.context.view_layer.update();f=e['frames'][tick];im=Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA');origin=[e['display_position'][j]+f['offset'][j]for j in range(2)];overlay=Image.new('RGBA',im.size);d=ImageDraw.Draw(overlay);row={'tick':tick,'wheels':{}}
  for axle in [0,76]:
   obj=scene.objects[f'Wheel rim {axle} 1'];verts=[obj.matrix_world@v.co for v in obj.data.vertices];xy=[(v.x-origin[0],-v.y*s-v.z*c-origin[1])for v in verts];colors={0:'#48eaff',76:'#ff82c5'}
   # Mesh edges are diagnostic overlays, not inferred alpha or source ownership.
   for edge in obj.data.edges:d.line([xy[edge.vertices[0]],xy[edge.vertices[1]]],fill=colors[axle],width=1)
   row['wheels'][str(axle)]={'minimum_z':min(v.z for v in verts),'source_bounds':[min(p[0]for p in xy),min(p[1]for p in xy),max(p[0]for p in xy),max(p[1]for p in xy)]}
  bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);over=bg.copy();over.alpha_composite(overlay);card=Image.new('RGB',(600,220),'#122337');
  for j,img in enumerate([bg,over]):
   img.thumbnail((300,200),Image.Resampling.NEAREST);card.paste(img.convert('RGB'),(j*300,20))
  ImageDraw.Draw(card).text((6,4),f'Native tick{tick} | cyan front / pink rear rigid mesh overlay',fill='white');sheet=sheets.setdefault(tick//9,Image.new('RGB',(1800,660),'#122337'));sheet.paste(card,((tick%9)%3*600,(tick%9)//3*220));records.append(row)
 for k,sheet in sheets.items():sheet.save(out/f'frames-{k*9:02d}-{min(60,k*9+8):02d}.png')
 (out/'report.json').write_text(json.dumps({'status':'PRIVATE_NATIVE_OVERLAYS_PENDING_VISUAL_REVIEW','model_sha256':m['model_sha256'],'frames':records,'limits':['Mesh wire overlays include source-occluded wheel arcs; not all wire pixels are visible expected pixels.','Original native pixels remain unchanged in left panels.','Flat-ground convention; terrain and breakup not audited here.']},indent=2)+'\n')
finally:release()

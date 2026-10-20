"""Render all saved bank bookmarks on a contrasting review background."""
import sys,json,hashlib,shutil
from pathlib import Path
import bpy
from PIL import Image
model,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();root=Path(__file__).resolve().parents[3];sys.path[:0]=[str(root/'level-editor/refinement'),str(root/'level-editor/refinement/blender')];from render_slots import acquire,release
from render_views import render_views
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pin=sha(model)
def guard():
 assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
 assert shutil.disk_usage(out.parent).free>=10*1024**3
 assert sha(model)==pin
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=8;s.cycles.seed=17;s.cycles.use_denoising=False;s.cycles.filter_width=1.5;s.render.threads_mode='FIXED';s.render.threads=2;s.render.film_transparent=True;s.render.image_settings.color_mode='RGBA';s.view_settings.view_transform='Standard';s.display.shading.background_type='WORLD';s.world.color=(.012,.025,.045);out.mkdir();records=render_views(s.name,{f'view-{i}':f'Bank view{i}'for i in range(8)},out/'views',width=384)
 for mode in ['textured','solid']:
  sheet=Image.new('RGB',(1536,768),'#102033')
  for i in range(8):
   im=Image.open(out/'views'/f'view-{i}-{mode}.png').convert('RGBA');bg=Image.new('RGBA',im.size,'#102033');bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),((i%4)*384,(i//4)*384))
  sheet.save(out/f'{mode}8.png')
 guard();(out/'receipt.json').write_text(json.dumps({'status':'SAVED_EIGHT_VIEWS_REQUIRE_VISUAL_REVIEW','model_sha256':pin,'records':records,'top_left':'Bank view0, retained original-source bookmark','filter_width':1.5,'background':'#102033','limits':['Orbit review uses normal1.5 reconstruction filter; pixel-exact source diagnostic is separate','Source ownership and unknown bank surfaces remain unresolved']},indent=2)+'\n')
finally:release()

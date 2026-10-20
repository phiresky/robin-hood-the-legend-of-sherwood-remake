"""Reopen one saved bank candidate and render its exact native pixel grid."""
import sys, math, json, hashlib, shutil
from pathlib import Path
import bpy
from mathutils import Vector
model,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();assert pool.name=='render-slots'and pool.parent.name=='lincoln-refinement'
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'level-editor/refinement'))
from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pin=sha(model)
def guard():
 assert sha(model)==pin
 assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
 assert shutil.disk_usage(out.parent).free>=10*1024**3
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));scene=bpy.context.scene;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));target=Vector((350,-260/s,0));cam=bpy.data.objects.new('Bank native diagnostic',bpy.data.cameras.new('Bank native diagnostic'));scene.collection.objects.link(cam);cam.data.type='ORTHO';cam.data.sensor_fit='HORIZONTAL';cam.data.ortho_scale=700;cam.data.clip_end=10000;cam.location=target+ray*5000;cam.rotation_euler=(-ray).to_track_quat('-Z','Y').to_euler();scene.camera=cam;scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.seed=17;scene.cycles.filter_width=.01;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=700;scene.render.resolution_y=520;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';out.mkdir();scene.render.filepath=str(out/'native.png');bpy.ops.render.render(write_still=True);guard();(out/'receipt.json').write_text(json.dumps({'status':'SAVED_NATIVE_RENDER_REQUIRES_VISUAL_REVIEW','model_sha256':pin,'image_sha256':sha(out/'native.png'),'filter_width':.01,'limits':['Isolated bank; foreign native foliage and runtime filtering not included.']},indent=2)+'\n')
finally:release()

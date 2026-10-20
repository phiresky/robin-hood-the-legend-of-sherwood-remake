"""Review a private sparse source assignment using saved materials and geometry."""
import sys,json,hashlib,math,shutil
from pathlib import Path
import bpy,numpy as np
from mathutils import Vector
from PIL import Image
base,model,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pins={str(p):sha(p)for p in [base,model]}
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3
 for p,h in pins.items():assert sha(Path(p))==h
S,C=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-C,S))
def setup(path):
 bpy.ops.wm.open_mainfile(filepath=str(path.resolve()));scene=bpy.context.scene;own=[o for o in scene.objects if o.type=='MESH'and(o.name.startswith('Tree01 ')or o.name.startswith('Provisional Tree01 wood'))]
 for o in scene.objects:
  if o.type=='MESH':o.hide_render=o not in own
 scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.seed=17;scene.cycles.use_denoising=False;scene.cycles.transparent_max_bounces=256;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';cam=bpy.data.objects.new('Sparse bark review camera',bpy.data.cameras.new('Sparse bark review camera'));scene.collection.objects.link(cam);cam.data.type='ORTHO';cam.data.sensor_fit='HORIZONTAL';cam.data.clip_end=10000;scene.camera=cam;return scene,cam,own
def render(scene,cam,name,direction,target,w,h,scale):
 cam.location=target+direction*5000;cam.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler();cam.data.ortho_scale=scale;scene.render.resolution_x=w;scene.render.resolution_y=h;scene.render.filepath=str(out/name);bpy.ops.render.render(write_still=True)
guard();acquire(directory=pool)
try:
 guard();out.mkdir();scene,cam,own=setup(base);render(scene,cam,'before-native.png',ray,Vector((228,-132.5/S,0)),456,265,456);scene,cam,own=setup(model);render(scene,cam,'after-native.png',ray,Vector((228,-132.5/S,0)),456,265,456);points=np.array([list(o.matrix_world@v.co)for o in own for v in o.data.vertices]);center=Vector((points.min(0)+points.max(0))/2);scale=max(np.ptp(points,axis=0))*1.2;sheet=Image.new('RGB',(1280,640),'#142938')
 for i in range(8):
  a=math.radians(i*45);name=f'view-{i}.png';render(scene,cam,name,Vector((math.sin(a)*C,-math.cos(a)*C,S)),center,320,320,scale);im=Image.open(out/name).convert('RGBA');bg=Image.new('RGBA',im.size,'#142938');bg.alpha_composite(im);sheet.paste(bg.convert('RGB'),((i%4)*320,(i//4)*320))
 sheet.save(out/'eight.png');guard();(out/'receipt.json').write_text(json.dumps({'status':'RENDERED_REQUIRES_SELF_REVIEW','pins':pins,'images':{p.name:sha(p)for p in out.glob('*.png')},'scope':'147 approved source bark pixels only; old materials preserved; no geometry or hidden fill approval'},indent=2)+'\n')
finally:release()

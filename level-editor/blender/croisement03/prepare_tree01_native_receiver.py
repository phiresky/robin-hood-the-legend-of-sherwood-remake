"""Freeze actual tree/bank receiver for ordered native preview, with observed loops excluded."""
import sys,json,hashlib,math,shutil
from pathlib import Path
import bpy
from mathutils import Vector
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'));from render_slots import acquire,release
model,output,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not output.exists();digest=hashlib.sha256(model.read_bytes()).hexdigest()
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(output.parent).free>=10*1024**3;assert hashlib.sha256(model.read_bytes()).hexdigest()==digest
def fingerprint(o):return hashlib.sha256(json.dumps({'world':list(map(list,o.matrix_world)),'v':[list(v.co)for v in o.data.vertices],'f':[list(p.vertices)for p in o.data.polygons]},separators=(',',':')).encode()).hexdigest()
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(model.resolve()));bpy.context.view_layer.update();before={o.name:fingerprint(o)for o in bpy.context.scene.objects if o.type=='MESH'};exclude=['Tree01 observed native frame0 provisional cells','Tree01 observed native proposed static samples'];assert all(n in before for n in exclude)
 bpy.ops.object.select_all(action='DESELECT');rows=[]
 for o in bpy.context.scene.objects:
  if o.type!='MESH':continue
  o.hide_render=o.name in exclude;o.select_set(o.name not in exclude);rows.append({'name':o.name,'retained_as_static_receiver':o.name not in exclude,'geometry_sha256':before[o.name]})
 output.mkdir();bpy.ops.export_scene.gltf(filepath=str((output/'receiver.glb').resolve()),export_format='GLB',use_selection=True,export_animations=False,export_yup=True)
 scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=456;scene.render.resolution_y=265;scene.render.resolution_percentage=100;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.film_transparent=True;scene.view_settings.view_transform='Standard'
 s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));target=Vector((228,-132.5/s,0));camera=bpy.data.objects.new('Native receiver diagnostic',bpy.data.cameras.new('Native receiver diagnostic'));scene.collection.objects.link(camera);camera.data.type='ORTHO';camera.data.ortho_scale=456;camera.data.sensor_fit='HORIZONTAL';camera.data.clip_end=10000;camera.location=target+ray*5000;camera.rotation_euler=(-ray).to_track_quat('-Z','Y').to_euler();scene.camera=camera;scene.render.filepath=str(output/'receiver-native.png');bpy.ops.render.render(write_still=True)
 assert before=={o.name:fingerprint(o)for o in scene.objects if o.type=='MESH'};assert hashlib.sha256(model.read_bytes()).hexdigest()==digest
 report={'status':'PRIVATE_STATIC_RECEIVER_FOR_ORDERED_PREVIEW','source_model_sha256':digest,'omitted':exclude,'objects':rows,'native_frame':[0,0,456,265],'files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in output.iterdir()if p.is_file()},'limits':['Both unapproved observed cell objects omitted only from derivative; full native shared animation owns dynamic pixels. Static proposal ownership remains pending.','Retains all wood, actual inferred crown and bank meshes with exact geometry and transforms.','No source model mutation, canonical publication or gameplay change.','Native focused frame only; full bank morphology, physical source depth and source completeness not certified.']};(output/'receipt.json').write_text(json.dumps(report,indent=2)+'\n')
finally:release()

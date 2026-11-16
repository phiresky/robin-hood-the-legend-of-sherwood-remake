"""Join frozen bank and neighboring tree receivers for native-source qualification."""
import sys,json,hashlib,math,shutil,re
from pathlib import Path
import bpy
from mathutils import Matrix,Vector
args=sys.argv[sys.argv.index('--')+1:];bank,tree18,tree01,out,pool=map(Path,args[:5]);filter_width=float(args[5])if len(args)>5 else 1.5;assert 0.01<=filter_width<=1.5;assert not out.exists();root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pins={str(p):sha(p)for p in [bank,tree18,tree01]}
def guard():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(out.parent).free>=10*1024**3
 for p,h in pins.items():assert sha(Path(p))==h
S,C=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-C,S));guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.open_mainfile(filepath=str(bank.resolve()));scene=bpy.context.scene;before=set(scene.objects);labels={o.name:('bank'if o.name.startswith('Candidate bank ')else'retained-context')for o in scene.objects if o.type=='MESH'}
 with bpy.data.libraries.load(str(tree01.resolve()),link=False)as(src,dst):dst.objects=[n for n in src.objects if n.startswith('Provisional Tree01 wood')or n=='Tree01 inferred crown backs only']
 assert len(dst.objects)==3
 for o in dst.objects:scene.collection.objects.link(o);o.hide_render=False;labels[o.name]='tree01'
 before18=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(tree18.resolve()));imported=set(scene.objects)-before18;offset=Matrix.Translation((437,-869,0));phases=[]
 for o in imported:
  o.animation_data_clear()
  if o.parent not in imported:o.matrix_world=offset@o.matrix_world
  if re.fullmatch(r'tree18-source-phase-\d\d',o.name):phases.append(o)
 assert len(phases)==14,len(phases)
 for o in imported:
  if o.type=='MESH':labels[o.name]='tree18';o.hide_render=False
 for p in phases:
  for o in [p,*p.children_recursive]:o.hide_render=True
 bpy.context.view_layer.update();out.mkdir();scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.filter_width=filter_width;scene.cycles.seed=17;scene.cycles.use_denoising=False;scene.cycles.transparent_max_bounces=256;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=700;scene.render.resolution_y=520;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';target=Vector((350,-260/S,0));cam=bpy.data.objects.new('Joined source camera',bpy.data.cameras.new('Joined source camera'));scene.collection.objects.link(cam);cam.data.type='ORTHO';cam.data.sensor_fit='HORIZONTAL';cam.data.ortho_scale=700;cam.data.clip_end=10000;cam.location=target+ray*5000;cam.rotation_euler=(-ray).to_track_quat('-Z','Y').to_euler();scene.camera=cam;scene.render.filepath=str(out/'joined-static-native.png');bpy.ops.render.render(write_still=True)
 colors={'bank':(1,0,0,1),'tree18':(0,1,0,1),'tree01':(0,0,1,1),'retained-context':(1,1,0,1)};cache={}
 for o in scene.objects:
  if o.type!='MESH':continue
  label=labels[o.name]
  for slot in o.material_slots:
   old=slot.material
   if old is None:continue
   key=(old.name,label)
   if key not in cache:
    mat=old.copy();mat.name='Diagnostic owner '+label+' '+old.name
    for n in mat.node_tree.nodes:
     if n.type=='BSDF_PRINCIPLED':
      for name in ['Base Color','Emission Color','Metallic','Specular IOR Level']:
       for l in list(n.inputs[name].links):mat.node_tree.links.remove(l)
      n.inputs['Base Color'].default_value=(0,0,0,1);n.inputs['Emission Color'].default_value=colors[label];n.inputs['Emission Strength'].default_value=1;n.inputs['Metallic'].default_value=0;n.inputs['Specular IOR Level'].default_value=0
     if n.type=='EMISSION':
      for l in list(n.inputs['Color'].links):mat.node_tree.links.remove(l)
      n.inputs['Color'].default_value=colors[label];n.inputs['Strength'].default_value=1
    cache[key]=mat
   slot.material=cache[key]
 scene.render.filepath=str(out/'joined-receiver-classes.png');bpy.ops.render.render(write_still=True);guard();(out/'receipt.json').write_text(json.dumps({'status':'JOINED_STATIC_CONTEXT_REQUIRES_NATIVE_COMPOSITION_AND_REVIEW','pins':pins,'pixel_filter_width':filter_width,'frame_xywh':[0,0,700,520],'tree18_map_translation':[437,-869,0],'tree18_observed_phases_omitted':[p.name for p in phases],'tree01_observed_cells_omitted':True,'objects':labels,'images':{p.name:sha(p)for p in out.glob('*.png')},'limits':['Temporary receiver assembly only; no original mesh or source artwork mutation','Native observed layers must be composed separately using their authored ordering','Receiver class image is a visibility diagnostic, not a material or ownership approval','Both bank and tree01 geometry remain provisional']},indent=2)+'\n')
finally:release()

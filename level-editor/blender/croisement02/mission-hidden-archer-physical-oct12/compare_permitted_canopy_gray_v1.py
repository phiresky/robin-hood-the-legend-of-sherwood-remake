"""Compare actual alpha and solid canopy structure with only the permitted trees."""
from pathlib import Path
import bpy,json,math
import numpy as np
from mathutils import Vector,Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02';OUT=B/'profile01-current-input-v1/permitted-gray-comparison-v1';OUT.mkdir(exist_ok=False)
subjects=[('leicester-southeast-cottage-tree',B/'permitted-reference-transfer-oct13-v1/models/leicester-southeast-cottage-tree/model.glb'),('leicester-moat-bank-tree',B/'permitted-reference-transfer-oct13-v1/models/leicester-moat-bank-tree/model.glb'),('candidate-v12',B/'profile01-current-input-v1/eight-clusters-transverse-v12/model.blend')];rows=[]
for name,path in subjects:
 if path.suffix=='.blend':bpy.ops.wm.open_mainfile(filepath=str(path));objects=[o for o in bpy.context.scene.objects if o.type=='MESH']
 else:
  bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.ops.import_scene.gltf(filepath=str(path));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'];objects=[o for o in objects if any('crown' in (s.material.name.lower()if s.material else '')for s in o.material_slots)]
  for o in bpy.context.scene.objects:
   if o.type=='MESH':o.hide_render=o not in objects
 gray=bpy.data.materials.new(name+' opaque structure');gray.use_nodes=True;gray.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.42,.42,.42,1);gray.node_tree.nodes.get('Principled BSDF').inputs['Roughness'].default_value=1
 slots={}
 for o in objects:
  slots[o.name]=[]
  for slot in o.material_slots:
   m=slot.material.copy();m.name+=' equal neutral RGB';slots[o.name].append(m)
   for n in m.node_tree.nodes:
    if n.type in ['BSDF_PRINCIPLED','EMISSION']:
     names=['Base Color','Emission Color']if n.type=='BSDF_PRINCIPLED'else ['Color']
     for key in names:
      socket=n.inputs.get(key)
      if socket:
       for link in list(socket.links):m.node_tree.links.remove(link)
       socket.default_value=(.42,.42,.42,1)
     if n.type=='BSDF_PRINCIPLED':n.inputs['Roughness'].default_value=1
     if n.inputs.get('Emission Strength'):n.inputs['Emission Strength'].default_value=0
   slot.material=m
 points=np.array([o.matrix_world@Vector(c)for o in objects for c in o.bound_box]);center=Vector((points.min(0)+points.max(0))/2);span=float(np.linalg.norm(points.max(0)-points.min(0)))*1.1
 scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.7;scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
 bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.ortho_scale=span;cam.data.clip_end=10000;scene.camera=cam;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c))
 for mode in ['alpha','solid']:
  for o in objects:
   for i,slot in enumerate(o.material_slots):slot.material=slots[o.name][i]if mode=='alpha'else gray
  for angle in [45,90]:
   turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*(span*2);cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();p=OUT/f'{name}-{mode}-{angle}.png';scene.render.filepath=str(p);bpy.ops.render.render(write_still=True);im=Image.open(p).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);bg.convert('RGB').save(p);rows.append(dict(subject=name,mode=mode,angle=angle,path=str(p)))
(OUT/'report.json').write_text(json.dumps(dict(status='STRUCTURAL_COMPARISON_ONLY',rows=rows,limits=['Neutral RGB derivative, original alpha links retained.','Opaque solid views deliberately ignore cutout alpha.','Native source data and models are unchanged.']),indent=2)+'\n')

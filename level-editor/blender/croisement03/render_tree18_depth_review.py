"""Saved GLB source/side/rear checks with contrasting backgrounds and lit solids."""
import os,sys,json,math,re,hashlib
from pathlib import Path
import bpy
from mathutils import Vector
assert os.environ.get('TREE18_FOCUSED_ADMITTED')=='1'
args=sys.argv[sys.argv.index('--')+1:];model=Path(args[0]);output=Path(args[1]);output.mkdir(parents=True,exist_ok=False)
bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model));s=bpy.context.scene
# Remove imported animation evaluation only in the diagnostic scene; choose phase00.
for ob in s.objects:
 ob.animation_data_clear()
 if re.fullmatch(r'tree18-source-phase-\d\d',ob.name):ob.scale=(1,1,1)if ob.name.endswith('00')else(0,0,0)
bpy.context.view_layer.update()
s.render.engine='CYCLES';s.cycles.samples=8;s.cycles.transparent_max_bounces=128;s.render.resolution_x=900;s.render.resolution_y=900;s.render.resolution_percentage=100;s.render.film_transparent=False;s.view_settings.view_transform='Standard';s.world=bpy.data.worlds.new('Contrasting navy');s.world.use_nodes=True;s.world.node_tree.nodes.get('Background').inputs[0].default_value=(.015,.045,.075,1);s.world.node_tree.nodes.get('Background').inputs[1].default_value=.6
camdata=bpy.data.cameras.new('Native source camera');cam=bpy.data.objects.new('Native source camera',camdata);s.collection.objects.link(cam);s.camera=cam;camdata.type='ORTHO';camdata.ortho_scale=620;camdata.clip_end=5000
# Target the source-supported crown and trunk, not invisible vertices outside alpha.
center=Vector((-28,-15,190))
lightdata=bpy.data.lights.new('Solid key','SUN');lightdata.energy=3;lightdata.angle=.4;light=bpy.data.objects.new('Solid key',lightdata);s.collection.objects.link(light);light.location=center+Vector((-400,-700,1000));light.rotation_euler=(center-light.location).to_track_quat('-Z','Y').to_euler()
# Neutral illumination and navy camera background are independent.
world=s.world.node_tree;ambient=world.nodes.new('ShaderNodeBackground');ambient.inputs[0].default_value=(.65,.65,.65,1);ambient.inputs[1].default_value=.5;path=world.nodes.new('ShaderNodeLightPath');mix=world.nodes.new('ShaderNodeMixShader');world.links.new(path.outputs['Is Camera Ray'],mix.inputs[0]);world.links.new(ambient.outputs[0],mix.inputs[1]);world.links.new(world.nodes.get('Background').outputs[0],mix.inputs[2]);world.links.new(mix.outputs[0],world.nodes.get('World Output').inputs['Surface'])
materials=list(bpy.data.materials)
# Preserve each imported alpha network while replacing color for lit solid review.
solid=[]
for mat in materials:
 if not mat.use_nodes:continue
 clone=mat.copy();clone.name='Solid '+mat.name
 for node in clone.node_tree.nodes:
  if node.type=='BSDF_PRINCIPLED':
   for name in ['Base Color','Emission Color']:
    for link in list(node.inputs[name].links):clone.node_tree.links.remove(link)
   node.inputs['Base Color'].default_value=(.55,.65,.7,1);node.inputs['Emission Color'].default_value=(0,0,0,1);node.inputs['Roughness'].default_value=.8
  if node.type=='EMISSION':
   # glTF unlit can use emission directly; replace it with diffuse but retain upstream alpha mix.
   diffuse=clone.node_tree.nodes.new('ShaderNodeBsdfDiffuse');diffuse.inputs['Color'].default_value=(.55,.65,.7,1)
   for link in list(node.outputs[0].links):clone.node_tree.links.new(diffuse.outputs[0],link.to_socket)
 solid.append((mat,clone))
substitutes=dict(solid);slots=[(ob,slot,slot.material)for ob in s.objects if ob.type=='MESH'for slot in ob.material_slots]
views=list(range(8)) if os.environ.get('TREE18_ALL_VIEWS')=='1' else [0,2,4]
layer_diagnostic=os.environ.get('TREE18_DIAGNOSTIC_LAYERS')=='1'
for mode in (['source-only','inferred-only'] if layer_diagnostic else ['textured','solid']):
 if layer_diagnostic:
  for ob in s.objects:
   if ob.type!='MESH':continue
   names=[slot.material.name for slot in ob.material_slots if slot.material]
   is_source=any('observed front'in name or 'observed patch UNKNOWN reverse'in name for name in names)
   is_inferred=any(name in ('EXPLICIT_UNKNOWN_LEAF_INTERIOR','Tree18 local leaf clusters UNKNOWN')for name in names)
   ob.hide_render=(is_source if mode=='inferred-only' else is_inferred)
 for ob,slot,mat in slots:slot.material=substitutes.get(mat,mat)if mode=='solid'else mat
 for i in views:
  angle=i*math.pi/4;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+direction*1800;cam.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler();s.render.filepath=str(output/f'{mode}-{i}.png');bpy.ops.render.render(write_still=True)
(output/'receipt.json').write_text(json.dumps({'model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'views':views,'layer_diagnostic':layer_diagnostic,'phase':0,'limits':['Saved-model review only; geometry approval, source and neighbor guards remain separate.','Imported animation cleared only for diagnostic phase selection; model untouched.','Original camera direction at view0; source pixel comparison handled separately.']},indent=2))

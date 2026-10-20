"""Inspect the initial inferred foliage and its retained tree contact."""
from pathlib import Path
import bpy,math,json,hashlib,sys
from mathutils import Vector,Matrix
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase='initial';P=B/'grazing-wood-lobes-v25';OUT=B/'initial-saved-wood-context-v34';OUT.mkdir(exist_ok=False)
bpy.ops.wm.open_mainfile(filepath=str(P/'model.blend'))
for o in list(bpy.context.scene.objects):
 if o.type=='MESH':bpy.data.objects.remove(o,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(B/'initial-saved-model-v27/model.glb'))
for mat in {mat for ob in bpy.context.scene.objects if ob.type=='MESH' for mat in ob.data.materials if mat}:
 assert mat.use_backface_culling
 nodes=mat.node_tree.nodes;surface=next(n for n in nodes if n.type=='OUTPUT_MATERIAL').inputs['Surface'];shader=surface.links[0].from_socket;geometry=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');transparent=nodes.new('ShaderNodeBsdfTransparent');links=mat.node_tree.links;links.new(geometry.outputs['Backfacing'],mix.inputs[0]);links.new(shader,mix.inputs[1]);links.new(transparent.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],surface)
context=B/'source-role-components-v1/tree00-source-components.glb';bpy.ops.import_scene.gltf(filepath=str(context))
crowns=[o for o in bpy.context.scene.objects if o.type=='MESH' and ' / Crown' in o.name];assert len(crowns)==1;crowns[0].hide_render=True
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=512;scene.cycles.samples=12;scene.render.film_transparent=True;rows=[]
for label,angle in [('native',0),('oblique',45),('side',90)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);ImageDraw.Draw(bg).text((8,8),'WOOD CONTACT DIAGNOSTIC - RETAINED CROWN HIDDEN',fill='white');bg.convert('RGB').save(OUT/(label+'-contrast.png'));rows.append(label)
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_CONTEXT_DIAGNOSTIC',model_sha256=hashlib.sha256((B/'initial-saved-model-v27/model.glb').read_bytes()).hexdigest(),tree_sha256=hashlib.sha256(context.read_bytes()).hexdigest(),views=rows,limits=['Retained crown hidden for wood-contact inspection only; no asset mutation. Not runtime qualification.','Foliage geometry and inferred alpha remain unapproved.']),indent=2))

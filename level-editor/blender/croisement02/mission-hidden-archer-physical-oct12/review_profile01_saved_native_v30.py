"""Inspect the saved GLB with its single-sided material semantics in Cycles."""
from pathlib import Path
import bpy,json,hashlib,math
from PIL import Image,ImageDraw
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'initial-saved-native-v30';OUT.mkdir(exist_ok=False);glb=B/'initial-saved-model-v27/model.glb'
bpy.ops.wm.open_mainfile(filepath=str(B/'grazing-wood-lobes-v25/model.blend'))
for ob in list(bpy.context.scene.objects):
 if ob.type=='MESH':bpy.data.objects.remove(ob,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(glb))
materials={mat for ob in bpy.context.scene.objects if ob.type=='MESH' for mat in ob.data.materials if mat}
for mat in materials:
 assert mat.use_backface_culling,mat.name
 nodes=mat.node_tree.nodes;output=next(n for n in nodes if n.type=='OUTPUT_MATERIAL');surface=output.inputs['Surface'];shader=surface.links[0].from_socket;geometry=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');transparent=nodes.new('ShaderNodeBsdfTransparent');links=mat.node_tree.links;links.new(geometry.outputs['Backfacing'],mix.inputs[0]);links.new(shader,mix.inputs[1]);links.new(transparent.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],surface)
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=256;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2

scene.render.resolution_x=90;scene.render.resolution_y=56;scene.render.resolution_percentage=100
scene.cycles.samples=64
center=Vector((159,-s*142-c*400,-c*142+s*400));cam.location=center+ray*350
cam.rotation_euler=Matrix((right,up,ray)).transposed().to_euler();cam.data.ortho_scale=90
for budget in [64,128]:
 scene.cycles.transparent_max_bounces=budget
 scene.render.filepath=str(OUT/f'native-{budget}.png');bpy.ops.render.render(write_still=True)
(OUT/'render.json').write_text(json.dumps(dict(model_sha256=hashlib.sha256(glb.read_bytes()).hexdigest(),native_bounds=[114,114,204,170],samples=64,transparent_budgets=[64,128],source=str(B/'eight-clusters-v11/initial/material-diagnostic-v11/known-source.png')),indent=2))

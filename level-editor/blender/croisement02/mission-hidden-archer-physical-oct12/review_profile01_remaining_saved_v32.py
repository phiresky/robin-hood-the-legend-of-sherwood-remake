"""Inspect the saved GLB with its single-sided material semantics in Cycles."""
from pathlib import Path
import bpy,json,hashlib,math,sys
from PIL import Image,ImageDraw
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase=sys.argv[sys.argv.index('--')+1];assert phase in ['transition-0','transition-1','applied'];source=B/'remaining-state-geometry-v32'/phase;glb=source/'saved/model.glb';assert json.loads((source/'alpha-contact-audit.json').read_text())['all_lobes_have_opaque_axis_crossing'];assert json.loads((source/'saved/native-center-ownership.json').read_text())['status']=='PASS_SAVED_NATIVE_CENTER_OWNERSHIP';assert json.loads((source/'saved/saved-geometry-material-audit.json').read_text())['model_sha256']==hashlib.sha256(glb.read_bytes()).hexdigest();OUT=source/'eight-view-review-v1';OUT.mkdir(exist_ok=False)
bpy.ops.wm.open_mainfile(filepath=str(source/'model.blend'))
for ob in list(bpy.context.scene.objects):
 if ob.type=='MESH':bpy.data.objects.remove(ob,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(glb))
materials={mat for ob in bpy.context.scene.objects if ob.type=='MESH' for mat in ob.data.materials if mat}
for mat in materials:
 assert mat.use_backface_culling,mat.name
 nodes=mat.node_tree.nodes;output=next(n for n in nodes if n.type=='OUTPUT_MATERIAL');surface=output.inputs['Surface'];shader=surface.links[0].from_socket;geometry=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');transparent=nodes.new('ShaderNodeBsdfTransparent');links=mat.node_tree.links;links.new(geometry.outputs['Backfacing'],mix.inputs[0]);links.new(shader,mix.inputs[1]);links.new(transparent.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],surface)
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=256;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2
corners=[ob.matrix_world@Vector(corner) for ob in scene.objects if ob.type=='MESH' for corner in ob.bound_box];low=Vector(tuple(min(v[k] for v in corners) for k in range(3)));high=Vector(tuple(max(v[k] for v in corners) for k in range(3)));center=(low+high)/2;extent=max((v-center).length for v in corners)*2.15;scene.render.film_transparent=True
solid=bpy.data.materials.new('Opaque geometry inspection');solid.use_nodes=True;solid.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.42,.42,.42,1)
rows=[]
for mode in ['textured','solid']:
 scene.view_layers[0].material_override=solid if mode=='solid' else None;sheet=Image.new('RGB',(1024,560),(24,66,95));draw=ImageDraw.Draw(sheet)
 for i,angle in enumerate(range(0,360,45)):
  turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*max(350,extent*2);cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=extent;scene.render.filepath=str(OUT/f'{mode}-{i:02}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);x=(i%4)*256;y=(i//4)*280;sheet.paste(bg.convert('RGB'),(x,y+24));draw.text((x+4,y+4),'Original art camera' if i==0 else f'{angle} degrees',fill='white');rows.append(dict(mode=mode,angle=angle,path=scene.render.filepath))
 sheet.save(OUT/f'eight-{mode}.png')
(OUT/'report.json').write_text(json.dumps(dict(status='SAVED_GLB_CULLING_REVIEW_PENDING',model_sha256=hashlib.sha256(glb.read_bytes()).hexdigest(),material_policy='Explicit single-sided shader in Cycles, matching saved glTF doubleSided=false',views=rows,limits=['This endpoint only; no geometry approval or synthesis.','Native center ownership CPU-qualified; actual GPU ownership and animation remain unqualified.','Solid views deliberately show opaque envelopes; textured views retain actual alpha.']),indent=2)+'\n')

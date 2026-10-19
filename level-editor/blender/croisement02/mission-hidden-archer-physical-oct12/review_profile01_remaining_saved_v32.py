"""Inspect the saved GLB with its single-sided material semantics in Cycles."""
from pathlib import Path
import bpy,json,hashlib,math,sys
from PIL import Image,ImageDraw
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';phase=sys.argv[sys.argv.index('--')+1];P=B/'remaining-state-geometry-v32'/phase;OUT=P/'review';OUT.mkdir(exist_ok=False);glb=P/'saved/model.glb';frame=next(r['frame'] for r in json.loads((B/'four-reference-state-inputs-v26/inputs.json').read_text())['rows'] if r['phase']==phase);center_art=[frame['top_left'][j]+frame['size'][j]/2 for j in range(2)]
bpy.ops.wm.open_mainfile(filepath=str(P/'model.blend'))
for ob in list(bpy.context.scene.objects):
 if ob.type=='MESH':bpy.data.objects.remove(ob,do_unlink=True)
bpy.ops.import_scene.gltf(filepath=str(glb))
materials={mat for ob in bpy.context.scene.objects if ob.type=='MESH' for mat in ob.data.materials if mat}
for mat in materials:
 assert mat.use_backface_culling,mat.name
 nodes=mat.node_tree.nodes;output=next(n for n in nodes if n.type=='OUTPUT_MATERIAL');surface=output.inputs['Surface'];shader=surface.links[0].from_socket;geometry=nodes.new('ShaderNodeNewGeometry');mix=nodes.new('ShaderNodeMixShader');transparent=nodes.new('ShaderNodeBsdfTransparent');links=mat.node_tree.links;links.new(geometry.outputs['Backfacing'],mix.inputs[0]);links.new(shader,mix.inputs[1]);links.new(transparent.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],surface)
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((center_art[0],-s*center_art[1]-c*400,-c*center_art[1]+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=256;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2
solid=bpy.data.materials.new('Opaque geometry inspection');solid.use_nodes=True;solid.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.42,.42,.42,1)
rows=[]
for mode in ['textured','solid']:
 scene.view_layers[0].material_override=solid if mode=='solid' else None;sheet=Image.new('RGB',(1024,560),(24,66,95));draw=ImageDraw.Draw(sheet)
 for i,angle in enumerate(range(0,360,45)):
  turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=frame['size'][0]+28 if i==0 else 180;scene.render.filepath=str(OUT/f'{mode}-{i:02}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);x=(i%4)*256;y=(i//4)*280;sheet.paste(bg.convert('RGB'),(x,y+24));draw.text((x+4,y+4),'Original art camera' if i==0 else f'{angle} degrees',fill='white');rows.append(dict(mode=mode,angle=angle,path=scene.render.filepath))
 sheet.save(OUT/f'eight-{mode}.png')
(OUT/'report.json').write_text(json.dumps(dict(status='SAVED_GLB_CULLING_REVIEW_PENDING',model_sha256=hashlib.sha256(glb.read_bytes()).hexdigest(),material_policy='Explicit single-sided shader in Cycles, matching saved glTF doubleSided=false',views=rows,limits=['One saved pose only; no geometry approval or synthesis.','Source domains and actual GPU ownership remain unqualified.','Solid views deliberately show opaque envelopes; textured views retain actual alpha.']),indent=2)+'\n')

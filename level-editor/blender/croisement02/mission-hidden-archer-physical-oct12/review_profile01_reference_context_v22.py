"""Inspect the initial inferred foliage and its retained tree contact."""
from pathlib import Path
import bpy,math,json,hashlib
from mathutils import Vector,Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'reference-context-v22';OUT.mkdir(exist_ok=False)
bpy.ops.wm.open_mainfile(filepath=str(B/'reference-alpha-lobes-v21/model.blend'))
context=B/'source-role-components-v1/tree00-source-components.glb';bpy.ops.import_scene.gltf(filepath=str(context))
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));scene.render.resolution_x=scene.render.resolution_y=512;scene.cycles.samples=12;rows=[]
for label,angle in [('native',0),('oblique',45),('side',90)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));rows.append(label)
(OUT/'report.json').write_text(json.dumps(dict(status='PRIVATE_CONTEXT_DIAGNOSTIC',tree_sha256=hashlib.sha256(context.read_bytes()).hexdigest(),views=rows,limits=['Static source-role context only, not actual runtime ownership or animation proof.','Foliage geometry and inferred alpha remain unapproved.']),indent=2))

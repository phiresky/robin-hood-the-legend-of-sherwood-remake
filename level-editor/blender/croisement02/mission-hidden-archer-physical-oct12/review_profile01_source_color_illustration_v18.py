"""Unapproved display-only illustration separating absent RGB from shape defects."""
from pathlib import Path
import bpy,json,math,hashlib
from mathutils import Vector,Matrix
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';OUT=B/'source-color-illustration-v18';OUT.mkdir(exist_ok=False);source=B/'local-rear-lobes-v17/model.blend';bpy.ops.wm.open_mainfile(filepath=str(source));changed=[]
for material in bpy.data.materials:
 if material.name.startswith('Inferred rear local-alpha lobe'):
  nodes=material.node_tree.nodes;tex=next(n for n in nodes if n.type=='TEX_IMAGE');bsdf=nodes.get('Principled BSDF');material.node_tree.links.new(tex.outputs['Color'],bsdf.inputs['Base Color']);changed.append(material.name)
assert len(changed)==8
scene=bpy.context.scene;cam=scene.camera;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((160,-s*143-c*400,-c*143+s*400));ray=Vector((0,-c,s));right=Vector((1,0,0));up=Vector((0,s,c));views=[]
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);card=Image.new('RGB',(256,280),(24,66,95));card.paste(bg.convert('RGB'),(0,24));ImageDraw.Draw(card).text((4,5),'SOURCE-COLOR ILLUSTRATION ONLY',fill='white');card.save(OUT/(label+'-labeled.png'));views.append(dict(label=label,path=str(OUT/(label+'-labeled.png'))))
(OUT/'report.json').write_text(json.dumps(dict(status='UNAPPROVED_DISPLAY_ONLY_SOURCE_COLOR_ILLUSTRATION',source_blend_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),modified_materials=changed,views=views,limits=['Existing local source-crop RGB is shown on inferred rear surfaces solely to distinguish absent color from geometry.','This is not texture synthesis, approved appearance, known-source evidence, or a production candidate.','No model exported or saved; original model, geometry, source fronts and alpha are unchanged.','V17 positive-facing classification remains a diagnostic; production must honor0.05projection floor.']),indent=2)+'\n')

"""Focused inferred rear foliage coverage; preserve observed front alpha."""
from pathlib import Path
import bpy,sys,json,math,hashlib,shutil
import numpy as np
from mathutils import Vector,Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'continuous-volumes-v5';OUT=B/'rear-coverage-v6';assert shutil.disk_usage(ROOT).free>10*1024**3;OUT.mkdir(exist_ok=False)
source=BASE/'initial/material-diagnostic-v5/model.blend';bpy.ops.wm.open_mainfile(filepath=str(source));body=bpy.data.objects['Private right-supported source foliage'];mesh=body.data;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));oldmat=list(mesh.materials)
rear=bpy.data.materials.new('Inferred continuous rear foliage, outward faces only');rear.use_nodes=True;n=rear.node_tree.nodes;bsdf=n.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1;trans=n.new('ShaderNodeBsdfTransparent');geo=n.new('ShaderNodeNewGeometry');mix=n.new('ShaderNodeMixShader');rear.node_tree.links.new(geo.outputs['Backfacing'],mix.inputs[0]);rear.node_tree.links.new(bsdf.outputs[0],mix.inputs[1]);rear.node_tree.links.new(trans.outputs[0],mix.inputs[2]);rear.node_tree.links.new(mix.outputs[0],n.get('Material Output').inputs[0]);rear.use_backface_culling=True;mesh.materials.append(rear)
count=0
for face in mesh.polygons:
 if face.normal.dot(ray)<0:face.material_index=2;count+=1
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;cam=scene.camera;center=Vector((160,-s*143-c*400,-c*143+s*400));right=Vector((1,0,0));up=Vector((0,s,c));rows=[]
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=center+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(32,61,88,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));rows.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
a=np.asarray(Image.open(OUT/'native.png').convert('RGBA'));b=np.asarray(Image.open(BASE/'initial/material-diagnostic-v5/known-native.png').convert('RGBA'));difference=np.any(a!=b,axis=2)
(OUT/'report.json').write_text(json.dumps(dict(status='FOCUSED_REAR_COVERAGE_HYPOTHESIS',source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),rear_faces=count,native_changed_pixels=int(difference.sum()),rows=rows,limits=['Continuous rear leaf coverage is inferred and not approved.','Rear faces use ordinary one-sided visibility; observed front alpha remains unchanged.','No geometry, UV, source image, or projection change.','Actual GLB and GPU equivalence not established.']),indent=2)+'\n')

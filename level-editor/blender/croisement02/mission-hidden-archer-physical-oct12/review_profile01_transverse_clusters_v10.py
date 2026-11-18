"""Branch-led lobes with transverse foliage, following only authorized trees."""
from pathlib import Path
import bpy,json,math,hashlib,shutil
import numpy as np
from mathutils import Vector,Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'four-volumes-v2';OUT=B/'transverse-clusters-v10';assert shutil.disk_usage(ROOT).free>10*1024**3;OUT.mkdir(exist_ok=False)
source=BASE/'initial/material-diagnostic-v2/model.blend';bpy.ops.wm.open_mainfile(filepath=str(source));s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s));spec=json.loads((BASE/'initial-spec.json').read_text());raw=Image.open(BASE/'initial/material-diagnostic-v2/known-source.png').convert('RGBA');lobes=[x for x in spec['controls']if x['kind']=='ellipsoid'];rows=[]
def xyz(p):x,y,z=p;return (x,-s*y-c*z,-c*y+s*z)
for i,lobe in enumerate(lobes):
 a=np.array(lobe['start']);b=np.array(lobe['end']);center=(a+b)/2;halfwidth=lobe['half_width'];depth=lobe['half_depth'];left=int(math.floor(center[0]-halfwidth));right=int(math.ceil(center[0]+halfwidth));top=int(math.floor(min(a[1],b[1])));bottom=int(math.ceil(max(a[1],b[1])));im=raw.crop((left-114,top-114,right-114,bottom-114));alpha=im.getchannel('A');white=Image.new('RGBA',im.size,(255,255,255,255));white.putalpha(alpha);path=OUT/f'cluster-{i}-inferred-side-alpha.png';white.save(path);image=bpy.data.images.load(str(path));image.pack();mat=bpy.data.materials.new(f'Cluster {i} inferred transverse foliage');mat.use_nodes=True;n=mat.node_tree.nodes;bsdf=n.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1;tex=n.new('ShaderNodeTexImage');tex.image=image;tex.interpolation='Closest';tex.extension='CLIP';trans=n.new('ShaderNodeBsdfTransparent');mix=n.new('ShaderNodeMixShader');mat.node_tree.links.new(tex.outputs['Alpha'],mix.inputs[0]);mat.node_tree.links.new(trans.outputs[0],mix.inputs[1]);mat.node_tree.links.new(bsdf.outputs[0],mix.inputs[2]);mat.node_tree.links.new(mix.outputs[0],n.get('Material Output').inputs[0]);q=[(center[0],top,center[2]-depth),(center[0],top,center[2]+depth),(center[0],bottom,center[2]+depth),(center[0],bottom,center[2]-depth)];mesh=bpy.data.meshes.new(f'Cluster {i} transverse surface');mesh.from_pydata([xyz(p)for p in q],[],[(0,1,2),(0,2,3)]);mesh.materials.append(mat);uv=mesh.uv_layers.new(name='Inferred side alpha');mapping=[(0,1),(1,1),(1,0),(0,0)];uv.data.foreach_set('uv',np.array([mapping[v.vertex_index]for v in mesh.loops],np.float32).ravel());ob=bpy.data.objects.new(mesh.name,mesh);bpy.context.collection.objects.link(ob);ob['appearance']='Inferred gray transverse foliage; source-lobe alpha reused as a side hypothesis.';rows.append(dict(cluster=i,art_depth_center=center.tolist(),alpha=str(path),native_projection='Exactly edge-on, constant art X'))
# A second inferred transverse orientation shares the native camera ray,
# so it adds side/rear leaf coverage without projecting an additional front area.
for i,lobe in enumerate(lobes):
 a=np.array(lobe['start']);b=np.array(lobe['end']);center=(a+b)/2;halfwidth=lobe['half_width'];depth=lobe['half_depth'];left=float(center[0]-halfwidth);right=float(center[0]+halfwidth);q=[(left,center[1],center[2]-depth),(right,center[1],center[2]-depth),(right,center[1],center[2]+depth),(left,center[1],center[2]+depth)];mesh=bpy.data.meshes.new(f'Cluster {i} second transverse surface');mesh.from_pydata([xyz(p)for p in q],[],[(0,1,2),(0,2,3)]);mesh.materials.append(bpy.data.materials[f'Cluster {i} inferred transverse foliage']);uv=mesh.uv_layers.new(name='Inferred side alpha');mapping=[(0,0),(1,0),(1,1),(0,1)];uv.data.foreach_set('uv',np.array([mapping[v.vertex_index]for v in mesh.loops],np.float32).ravel());ob=bpy.data.objects.new(mesh.name,mesh);bpy.context.collection.objects.link(ob);ob['appearance']='Inferred second transverse leaf distribution; not observed source pixels.'
# Subdivide each transverse patch into smaller, offset leaf clusters. Each
# remains edge-on in the native camera; the offsets are inferred interior depth.
for ob in list(bpy.context.scene.objects):
 if ob.type != 'MESH' or 'transverse surface' not in ob.name: continue
 original=[v.co.copy() for v in ob.data.vertices]
 for j in range(2):
  duplicate=ob.copy();duplicate.data=ob.data.copy();bpy.context.collection.objects.link(duplicate);duplicate.name=ob.name+f' subcluster {j}'
  center=sum(original,Vector())/len(original)
  for v,point in zip(duplicate.data.vertices,original):
   v.co=center+(point-center)*.68
   # Both art-axis offsets leave the card plane parallel to the source ray.
   if 'second' in ob.name:
    v.co+=Vector(xyz((0,(-1 if j==0 else 1)*8,(-1 if j==0 else 1)*6)))
   else:
    v.co+=Vector(xyz(((-1 if j==0 else 1)*5,(-1 if j==0 else 1)*8,(-1 if j==0 else 1)*6)))
 bpy.data.objects.remove(ob,do_unlink=True)
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;cam=scene.camera;camcenter=Vector((160,-s*143-c*400,-c*143+s*400));right=Vector((1,0,0));up=Vector((0,s,c));views=[];bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=camcenter+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(32,61,88,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));views.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
(OUT/'report.json').write_text(json.dumps(dict(status='FOCUSED_CLUSTERED_REFERENCE_CONSTRUCTION',source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),clusters=rows,views=views,references=['leicester-southeast-cottage-tree','leicester-moat-bank-tree'],limits=['Gray transverse foliage is inferred, not observed source texture.','Only initial state; remaining poses and actual GPU source fidelity unqualified.','Joined implicit woody support retained; transverse leaf surfaces are internal foliage structure.','Known grazing samples in old four-lobe envelope remain a separate fidelity hold.']),indent=2)+'\n')

"""Focused source-supported foliage outline with an inferred tapered back."""
from pathlib import Path
import bpy,sys,json,math,hashlib,shutil
import numpy as np
from mathutils import Vector,Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';BASE=B/'continuous-volumes-v5';OUT=B/'coarse-outline-v7';assert shutil.disk_usage(ROOT).free>10*1024**3;OUT.mkdir(exist_ok=False)
source=BASE/'initial/material-diagnostic-v5/model.blend';bpy.ops.wm.open_mainfile(filepath=str(source));body=bpy.data.objects['Private right-supported source foliage'];old=body.data;s,c=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-c,s))
im=np.asarray(Image.open(BASE/'initial/material-diagnostic-v5/known-source.png').convert('RGBA'));points=np.argwhere(im[:,:,3]>0)[:,::-1]+[114.5,114.5]
# A coarse convex botanical envelope, not individual pixel faces.
from mathutils.geometry import convex_hull_2d
vectors=[Vector((float(x),float(y)))for x,y in points];h=np.array([points[i]for i in convex_hull_2d(vectors)]);h=h if sum(h[i,0]*h[(i+1)%len(h),1]-h[(i+1)%len(h),0]*h[i,1]for i in range(len(h)))>0 else h[::-1];center=h.mean(0);h=center+(h-center)*1.025
spec=json.loads((BASE/'initial-spec.json').read_text());control=spec['controls'][-1];a=np.array(control['start']);b=np.array(control['end']);slope=(b[2]-a[2])/(b[0]-a[0]);intercept=a[2]-slope*a[0];count=len(h);q=[]
for fraction,depth in [(1,24),(.88,-10),(.55,-38)]:
 xy=center+(h-center)*fraction
 q.extend([[x,y,float(slope*x+intercept+depth)]for x,y in xy])
q.append([*center,float(slope*center[0]+intercept+32)]);front_center=len(q)-1;q.append([*center,float(slope*center[0]+intercept-43)]);back_center=len(q)-1
faces=[];materials=[]
# Ensure positive art-space normal on the front cap.
area=sum(h[i,0]*h[(i+1)%count,1]-h[(i+1)%count,0]*h[i,1]for i in range(count));assert area>0
for i in range(count):j=(i+1)%count;faces.append([front_center,i,j]);materials.append(0)
for ring in range(2):
 for i in range(count):j=(i+1)%count;faces.extend([[ring*count+i,(ring+1)*count+i,(ring+1)*count+j],[ring*count+i,(ring+1)*count+j,ring*count+j]]);materials.extend([1,1])
for i in range(count):j=(i+1)%count;faces.append([back_center,2*count+j,2*count+i]);materials.append(1)
q=np.array(q);xyz=np.c_[q[:,0],-s*q[:,1]-c*q[:,2],-c*q[:,1]+s*q[:,2]];mesh=bpy.data.meshes.new('Coarse inferred tapered leaf mass');mesh.from_pydata(xyz.tolist(),[],[f[::-1]for f in faces]);mesh.update();body.data=mesh;mesh.materials.append(old.materials[0]);rear=bpy.data.materials.new('Unknown outward-only inferred foliage');rear.use_nodes=True;n=rear.node_tree.nodes;bsdf=n.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1;trans=n.new('ShaderNodeBsdfTransparent');geo=n.new('ShaderNodeNewGeometry');mix=n.new('ShaderNodeMixShader');rear.node_tree.links.new(geo.outputs['Backfacing'],mix.inputs[0]);rear.node_tree.links.new(bsdf.outputs[0],mix.inputs[1]);rear.node_tree.links.new(trans.outputs[0],mix.inputs[2]);rear.node_tree.links.new(mix.outputs[0],n.get('Material Output').inputs[0]);rear.use_backface_culling=True;mesh.materials.append(rear);mesh.polygons.foreach_set('material_index',materials);mesh.polygons.foreach_set('use_smooth',np.ones(len(faces),bool));uv=mesh.uv_layers.new(name='Native source projection');coords=np.c_[(q[:,0]-114)/90,1-(q[:,1]-114)/56];uv.data.foreach_set('uv',coords[[loop.vertex_index for loop in mesh.loops]].astype(np.float32).ravel())
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=256;scene.render.resolution_percentage=100;scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;cam=scene.camera;camcenter=Vector((160,-s*143-c*400,-c*143+s*400));right=Vector((1,0,0));up=Vector((0,s,c));rows=[];bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'))
for label,angle in [('native',0),('oblique',45),('side',90),('rear',180)]:
 turn=Matrix.Rotation(math.radians(angle),3,'Z');direction=turn@ray;cam.location=camcenter+direction*350;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=116 if angle==0 else 180;scene.render.filepath=str(OUT/(label+'.png'));bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(32,61,88,255));bg.alpha_composite(im);bg.convert('RGB').save(OUT/(label+'-contrast.png'));rows.append(dict(label=label,path=str(OUT/(label+'-contrast.png'))))
(OUT/'report.json').write_text(json.dumps(dict(status='FOCUSED_COARSE_OUTLINE_NOT_APPROVED',outline_vertices=count,vertices=len(q),faces=len(faces),rows=rows,limits=['Coarse inferred initial leaf mass only; original woody attachment is not incorporated.','Rear taper/coverage inferred; front known texture unchanged.','Remaining states require source-supported concave branch outline, not reuse of initial hull.','GPU and independent source audit pending.']),indent=2)+'\n')

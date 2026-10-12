"""Focused saved-solid review of the isolated sprig prototype."""
from pathlib import Path
import bpy,numpy as np,json,math
from mathutils import Vector
ROOT=Path(__file__).resolve().parents[4]
OUT=ROOT/'level-editor/work/active/croisement02/connected-sprig-prototype-v1'
a=np.load(OUT/'solid-mesh.npz');v=a['art_depth_vertices'];faces=a['triangles'];v=v-v.mean(0);v[:,1]*=-1
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
mesh=bpy.data.meshes.new('One welded curved sprig');mesh.from_pydata(v.tolist(),[],faces[:,[0,2,1]].tolist());mesh.update();obj=bpy.data.objects.new('Connected source sprig solid prototype',mesh);bpy.context.collection.objects.link(obj)
for p in mesh.polygons:p.use_smooth=True
mat=bpy.data.materials.new('Geometry review only');mat.diffuse_color=(.35,.48,.2,1);obj.data.materials.append(mat)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=16;scene.cycles.use_denoising=True;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=512;scene.render.resolution_y=512;scene.render.resolution_percentage=100;scene.world.color=(.22,.22,.22)
bpy.ops.object.camera_add();camera=bpy.context.object;scene.camera=camera;camera.data.type='ORTHO';camera.data.ortho_scale=34
for i,p in enumerate([(20,15,35),(-20,15,10)]):
 bpy.ops.object.light_add(type='AREA',location=p);light=bpy.context.object;light.data.energy=1400 if i==0 else 700;light.data.shape='DISK';light.data.size=20;light.rotation_euler=(-light.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'solid-prototype.blend'))
for i,(name,direction)in enumerate([('original-art',(0,0,1)),('right-oblique',(1,.3,1)),('side',(1,0,.05)),('rear-underside',(-1,-.3,-1))]):
 camera.location=Vector(direction).normalized()*80;camera.rotation_euler=(-camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(OUT/f'solid-{i}-{name}.png');bpy.ops.render.render(write_still=True)
(OUT/'saved-solid-render.json').write_text(json.dumps(dict(status='SAVED_SOLID_GEOMETRY_REVIEW_ONLY',views=4,original_camera_first=True,materials='Review gray-green solid, no native texture qualification',receiver='Unchanged original remains separate; no contact claim'),indent=2)+'\n')

"""Saved material/native-scale review; invoke only with an existing shared lease."""
from pathlib import Path
import bpy,math,json,sys
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02'/(sys.argv[sys.argv.index('--')+1] if '--' in sys.argv else 'connected-sprig-candidate-v2');OUT=BASE/'saved-material-review-v1';OUT.mkdir(exist_ok=True)
r=math.radians(35);ray=Vector((0,-math.cos(r),math.sin(r)));right=Vector((1,0,0));up=Vector((0,math.sin(r),math.cos(r)));center=Vector((508,-(math.sin(r)*24.5+math.cos(r)*945),-math.cos(r)*24.5+math.sin(r)*945));views=[]
for frame in [0,7]:
 bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.context.scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(BASE/f'frame-{frame:02}.glb'));scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=16;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(0,0,0,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=0
 scene.view_settings.view_transform='Standard';scene.view_settings.look='None';scene.view_settings.exposure=0;scene.view_settings.gamma=1;scene.render.image_settings.color_mode='RGBA';scene.render.image_settings.file_format='PNG';scene.render.resolution_percentage=100
 # Sampler phase times are seconds; use the imported animation at the exact phase time.
 scene.render.fps=25;scene.frame_set(round(frame*.16*25))
 owner=next(o for o in scene.objects if o.type=='MESH' and o.name.startswith('Connected source-owned foliage cluster'))
 actual=[float(k.value) for k in owner.data.shape_keys.key_blocks[1:]];expected=[float(frame>0 and i==frame-1) for i in range(13)]
 assert len(actual)==13 and max(abs(a-b) for a,b in zip(actual,expected))<1e-6,(frame,actual,expected)
 bpy.ops.object.camera_add();camera=bpy.context.object;scene.camera=camera;camera.data.type='ORTHO';camera.data.ortho_scale=36;camera.data.clip_end=1000
 for i in range(8):
  turn=Matrix.Rotation(math.radians(i*45),3,'Z');direction=turn@ray;basis_right=turn@right;basis_up=turn@up;camera.location=center+direction*100;camera.rotation_euler=Matrix((basis_right,basis_up,direction)).transposed().to_euler();scene.render.resolution_x=512;scene.render.resolution_y=512;scene.render.filepath=str(OUT/f'phase-{frame:02}-view-{i}.png');bpy.ops.render.render(write_still=True);views.append(dict(frame=frame,view=i,path=scene.render.filepath,original_camera=i==0))
  if i==0:
   scene.render.resolution_x=36;scene.render.resolution_y=31;scene.render.filepath=str(OUT/f'phase-{frame:02}-native-scale.png');bpy.ops.render.render(write_still=True)
(OUT/'manifest.json').write_text(json.dumps(dict(status='SAVED_MATERIAL_REVIEW_PENDING_INSPECTION',views=views,native_window=[490,9,526,40],lighting='No external light; preserved saved emissive source textures. No material substitutions.',limits=['Not actual browser/native qualification.','Receiver identity unresolved; inferred geometry remains pending approval.']),indent=2)+'\n')

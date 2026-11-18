"""Render the transferred GLBs with their actual saved materials and approved cameras."""
from pathlib import Path
import bpy,json,sys,hashlib
from mathutils import Matrix
from PIL import Image
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/connected-sprig-candidate-v12';SOURCE=BASE/'rear-texture-transfer-v2';PHASE=int(sys.argv[sys.argv.index('--')+1]);OUT=SOURCE/f'saved-review-correct-poses-v3/phase-{PHASE:02}';OUT.mkdir(parents=True,exist_ok=False)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();model=SOURCE/f'frame-{PHASE:02}.glb';proof=json.loads((SOURCE/'report.json').read_text());assert sha(model)==proof['models'][PHASE]['sha256']
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.ops.import_scene.gltf(filepath=str(model));scene=bpy.context.scene
for ob in scene.objects:
 if ob.type=='MESH':
  ob.hide_render=not ob.name.startswith(('Connected source-owned foliage cluster','Reconstructed complementary crown receiver'))
  if ob.data.shape_keys:
   ob.data.shape_keys.animation_data_clear()
   for index,key in enumerate(ob.data.shape_keys.key_blocks):
    if index:key.value=float(PHASE>0 and index==PHASE)
scene.render.engine='CYCLES';scene.cycles.samples=16;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_x=scene.render.resolution_y=512;scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.55;scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
bpy.ops.object.camera_add();camera=bpy.context.object;scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_end=1500;frames=json.loads((BASE/'unknown-texture-input-v2/worker/modified/views.json').read_text());sheet=Image.new('RGB',(2048,1024),(24,66,95));rows=[]
bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'model.blend'),compress=True)
for view in frames['views']:
 i=view['index'];camera.matrix_world=Matrix(view['camera_matrix_world']);camera.data.ortho_scale=view['ortho_scale'];scene.render.filepath=str(OUT/f'view-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,(24,66,95,255));bg.alpha_composite(im);rgb=bg.convert('RGB');path=OUT/f'view-{i}-contrast.png';rgb.save(path);sheet.paste(rgb,((i%4)*512,(i//4)*512));rows.append(dict(index=i,original_camera=i==0,path=str(path),sha256=sha(path)))
sheet.save(OUT/'eight-textured.png');(OUT/'manifest.json').write_text(json.dumps(dict(status='SAVED_MATERIAL_REVIEW_PENDING',phase=PHASE,model_sha256=sha(model),explicit_pose=PHASE,morph_weights={ob.name:[k.value for k in ob.data.shape_keys.key_blocks[1:]]for ob in scene.objects if ob.type=='MESH'and ob.data.shape_keys},rows=rows,original_camera_top_left=True,background=[24,66,95],limits=['Protected front gray/yellow patches are retained original materials, outside this rear-only fill.','43 rear atlas texels use short inferred RGB continuation; original alpha is exact.','All14 GPU source comparisons and user appearance decision pending.']),indent=2)+'\n')

from pathlib import Path
import json,hashlib,sys,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'hidden-eave-house-saved-review-oct20-v1';P=O;I=L/'hidden-eave-bounded-foot-oct20-v1';V=L/'eave-saved-review-oct19-v2';B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();verification=json.loads((L/'hidden-eave-house-verification-oct20-v1/report.json').read_text());assert verification['status']=='PASS_SAVED_ROOFS_AND_SUPPORT_CONTACT';assert h(I/'candidate.blend')==verification['candidate_sha256'];qualification=json.loads((L/'hidden-eave-house-verification-oct20-v1/source-report.json').read_text());assert qualification['status']=='PASS_ALL_FIVE_SOURCE_DOMAINS';assert qualification['model_sha256']==verification['candidate_sha256'];assert not qualification['original_target_pixels_changed']and not qualification['new_target_pixels'];sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy
from source_projection_bake import bake
bpy.ops.wm.open_mainfile(filepath=str(I/'candidate.blend'));bpy.context.window.scene=bpy.data.scenes['york Refinement'];scene=bpy.context.scene;scene.render.threads_mode='FIXED';scene.render.threads=2
source=R/'level-editor/work/active/york/baseline/covered.png';mask=B/'six-receiver-diagnostics-v95/receiver-mask.json'
bake('york',source,O/'projection.json',receiver_nodes=[f'building-{n}'for n in [633,634,638,648,649]],projection_label='exterior',preserve_authored=False,source_mask_manifest=mask,hidden_fill='neutral',texels_per_unit=1,elevation_deg=35)
bpy.ops.wm.save_as_mainfile(filepath=str(P/'candidate.blend'));sha=h(P/'candidate.blend');bpy.ops.wm.open_mainfile(filepath=str(P/'candidate.blend'));bpy.context.window.scene=bpy.data.scenes['york Refinement'];scene=bpy.context.scene
records=[]
for short in ['red-roof-house','rear-gable-house']:
 asset='york-west-market-frontage-'+short;d=O/short;(d/'views').mkdir(parents=True);views=json.loads((V/short/'views.json').read_text());(d/'views.json').write_text(json.dumps(views,indent=2)+'\n');camera=bpy.data.objects.new('Saved material camera '+short,bpy.data.cameras.new('Saved material camera '+short));scene.collection.objects.link(camera);scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_start=.01;camera.data.clip_end=1000000;scene.render.resolution_percentage=100;scene.render.resolution_x=views['tile_size'][0];scene.render.resolution_y=views['tile_size'][1];scene.render.image_settings.file_format='PNG';scene.render.film_transparent=False
 if scene.world is None:scene.world=bpy.data.worlds.new('York review background')
 scene.world.use_nodes=True
 for node in scene.world.node_tree.nodes:
  if node.type=='BACKGROUND':node.inputs['Color'].default_value=(.025,.025,.04,1);node.inputs['Strength'].default_value=1
 working=set(bpy.data.collections['york Working'].all_objects)
 for ob in scene.objects:
  if ob.type=='MESH':ob.hide_render=ob not in working or ob.get('asset_group')!=asset
 assert sum(ob.type=='MESH' and not ob.hide_render for ob in scene.objects)>0
 from mathutils import Matrix
 for v in views['views']:
  camera.matrix_world=Matrix(v['camera_matrix_world']);camera.data.ortho_scale=v['ortho_scale'];scene.render.filepath=str(d/'views'/f"view-{v['index']}-saved-material.png");bpy.context.view_layer.update();bpy.ops.render.render(write_still=True)
 records.append({'asset':asset,'views':str(d/'views.json'),'saved_material_views':8,'lighting_scope':'Retained historical comparison lighting only; not new York artwork calibration or approved synthesis input'})
 # Restore the complete saved scene before generating the next asset's source ownership views.
 bpy.ops.wm.open_mainfile(filepath=str(P/'candidate.blend'));bpy.context.window.scene=bpy.data.scenes['york Refinement'];scene=bpy.context.scene
assert h(P/'candidate.blend')==sha
(O/'result.json').write_text(json.dumps({'status':'SAVED_SOURCE_BAKED_EAVES_AND_FOUNDATIONS_PENDING_VISUAL_REVIEW','model_sha256':sha,'model_path':str(P/'candidate.blend'),'input_sha256':verification['candidate_sha256'],'projection_report_sha256':h(P/'projection.json'),'rows':records,'canonical_writes':False,'approval_assumed':False},indent=2)+'\n')

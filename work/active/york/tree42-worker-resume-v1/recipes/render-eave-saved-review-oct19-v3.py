"""Bake actual saved source materials, then review the saved candidate in eight views."""
from pathlib import Path
import json,hashlib,sys,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'eave-saved-review-oct19-v3';V=L/'eave-saved-review-oct19-v2';P=L/'eave-projection-review-oct19-v1';I=L/'eave-continuation-oct19-retry-v1';B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();verification=json.loads((L/'eave-contact-verification-oct19-retry-v1/report.json').read_text());assert verification['status']=='PASS_SAVED_ROOFS_AND_SUPPORT_CONTACT';assert h(I/'candidate.blend')==verification['candidate_sha256'];construction=json.loads((I/'construction.json').read_text());assert h(I/'candidate.blend')==construction['model_sha256'];sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy
from source_projection_bake import bake
from refinement_review import render_review
assert h(P/'candidate.blend')=='c9ac05bc8c6ed73114ec7e26602022e566816c3179aa5f7dbf74f3a0d28a3d6d'
sha=h(P/'candidate.blend');bpy.ops.wm.open_mainfile(filepath=str(P/'candidate.blend'));bpy.context.window.scene=bpy.data.scenes['york Refinement'];scene=bpy.context.scene
source=R/'level-editor/work/active/york/baseline/covered.png';mask=B/'six-receiver-diagnostics-v95/receiver-mask.json'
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
(O/'result.json').write_text(json.dumps({'status':'SAVED_SOURCE_BAKED_EAVES_AND_FOUNDATIONS_PENDING_VISUAL_REVIEW','model_sha256':sha,'model_path':str(P/'candidate.blend'),'input_sha256':construction['model_sha256'],'projection_report_sha256':h(P/'projection.json'),'rows':records,'canonical_writes':False,'approval_assumed':False},indent=2)+'\n')

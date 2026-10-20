"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=P/'inferred-foot-contour-filter-repair-oct20-v1/model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='11a6375ababe77187244e8359446aad160bfe1ebfd7a013c02cb07865fe7acc3'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])

from mathutils import Matrix
D=P/'native-foot-repaired-composite-oct20-v2';manifest=B/rel.replace('/combined-candidate-v2','/crown/experiment/views.json');frames=json.loads(manifest.read_text());assert len(frames['views'])==8
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=512;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.threads_mode='FIXED';scene.render.threads=2
for frame in frames['views']:
 output=D/('view-'+str(frame['index'])+'.png');assert not output.exists()
 scene.camera.matrix_world=Matrix(frame['camera_matrix_world']);scene.camera.data.ortho_scale=frame['ortho_scale'];scene.camera.data.clip_end=100000;scene.render.filepath=str(output);bpy.ops.render.render(write_still=True)
(D/'eight-view-proof.json').write_text(json.dumps({'model_sha256':sha(model),'camera_manifest_sha256':sha(manifest),'eight_source_camera_first_views':True,'transparent_background':True},indent=2)+'\n');print('EIGHT_SAVED_MODEL_VIEWS_COMPLETE')

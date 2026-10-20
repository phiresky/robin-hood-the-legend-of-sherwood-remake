from pathlib import Path
import os,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
from mathutils import Matrix
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';I=L/'three-generated-surface-repair-oct20-v3';G=L/'three-house-selected-generation-oct20-v1/verified';O=L/'three-generated-surface-saved-review-oct20-v3';rows=[]
for row in json.loads((I/'report.json').read_text())['rows']:
 aid=row['asset'];model=I/aid/'worker.blend';assert hashlib.sha256(model.read_bytes()).hexdigest()==row['worker_out_sha256'];packet=next(G.rglob(aid));manifest=json.loads((packet/'views.json').read_text());bpy.ops.wm.open_mainfile(filepath=str(model));bpy.context.window.scene=bpy.data.scenes[manifest['scene_name']];scene=bpy.context.scene;dest=O/aid;dest.mkdir();camera=bpy.data.objects.new('Saved material review camera',bpy.data.cameras.new('Saved material review camera'));scene.collection.objects.link(camera);scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_start=.01;camera.data.clip_end=1000000;scene.render.resolution_percentage=100;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.film_transparent=True
 if scene.render.engine=='CYCLES':scene.cycles.samples=16
 names=set((manifest.get('render_object_names') or manifest['object_names']));assert names <= {o.name for o in scene.objects}
 for ob in scene.objects:
  if ob.type=='MESH':ob.hide_render=ob.name not in names
 for view in manifest['views']:
  crop=view['crop'];scene.render.resolution_x=crop['width'];scene.render.resolution_y=crop['height'];camera.matrix_world=Matrix(view['camera_matrix_world']);camera.data.ortho_scale=view['ortho_scale'];scene.render.filepath=str(dest/f"view-{view['index']}.png");bpy.context.view_layer.update();bpy.ops.render.render(write_still=True)
 rows.append({'asset':aid,'worker_sha256':row['worker_out_sha256'],'camera_manifest_sha256':hashlib.sha256((packet/'views.json').read_bytes()).hexdigest(),'views':8,'lighting':'Retained worker lighting; diagnostic saved-material review, not synthesis input.'});(O/'report.json').write_text(json.dumps({'status':'SAVED_VIEWS_PENDING_VISUAL_REVIEW','rows':rows,'canonical_writes':False},indent=2)+'\n')

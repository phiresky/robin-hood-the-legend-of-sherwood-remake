from pathlib import Path
import json,hashlib,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'hidden-eave-house-navy-review-oct20-v1';P=L/'hidden-eave-house-saved-review-oct20-v1';V=L/'eave-saved-review-oct19-v2';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();targets={'building-633','building-634','building-638','building-648','building-649'}
def signatures(path):
 bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.window.scene=bpy.data.scenes['york Refinement'];rows={}
 for o in bpy.data.collections['york Working'].all_objects:
  if o.type!='MESH':continue
  m=o.data;data={'matrix':[list(v)for v in o.matrix_world],'vertices':[list(v.co)for v in m.vertices],'faces':[list(p.vertices)for p in m.polygons]}
  if o.get('source_node')not in targets:
   data['uv']={u.name:[list(x.uv)for x in u.data]for u in m.uv_layers};data['material_indices']=[p.material_index for p in m.polygons];data['materials']=[x.name if x else None for x in m.materials]
  rows[o.name]=hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()
 return rows
before=signatures(L/'hidden-eave-bounded-foot-oct20-v1/candidate.blend');after=signatures(P/'candidate.blend');assert before==after,'Source bake changed geometry or outside UV/material bindings';sha=h(P/'candidate.blend');scene=bpy.context.scene
records=[]
for short in ['red-roof-house','rear-gable-house']:
 asset='york-west-market-frontage-'+short;d=O/short;(d/'views').mkdir(parents=True);views=json.loads((V/short/'views.json').read_text());(d/'views.json').write_text(json.dumps(views,indent=2)+'\n');camera=bpy.data.objects.new('Saved material camera '+short,bpy.data.cameras.new('Saved material camera '+short));scene.collection.objects.link(camera);scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_start=.01;camera.data.clip_end=1000000;scene.render.resolution_percentage=100;scene.render.resolution_x=views['tile_size'][0];scene.render.resolution_y=views['tile_size'][1];scene.render.image_settings.file_format='PNG';scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA'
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
(O/'result.json').write_text(json.dumps({'status':'EXACT_GEOMETRY_AND_OUTSIDE_BINDINGS_VERIFIED_RENDERED_PENDING_VISUAL_REVIEW','model_sha256':sha,'model_path':str(P/'candidate.blend'),'mesh_count':len(after),'geometry_equal_before_after_bake':True,'rows':records,'background':'Transparent saved-render background; gallery navy compositing only. Existing world illumination preserved.','canonical_writes':False},indent=2)+'\n')

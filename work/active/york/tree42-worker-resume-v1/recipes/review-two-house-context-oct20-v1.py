from pathlib import Path
import json,hashlib,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
from mathutils import Matrix,Vector
from mathutils.bvhtree import BVHTree
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'two-house-context-review-oct20-v1';M=L/'hidden-eave-house-saved-review-oct20-v1/candidate.blend';V=L/'hidden-eave-house-navy-review-oct20-v1';sha=hashlib.sha256(M.read_bytes()).hexdigest();assert sha=='5d03d187aad276ffd355acb5e1406d0e3e42a63f5056e569bb439eca1689dd82';rows=[]
for short in ['red-roof-house','rear-gable-house']:
 bpy.ops.wm.open_mainfile(filepath=str(M));bpy.context.window.scene=bpy.data.scenes['york Refinement'];scene=bpy.context.scene;asset='york-west-market-frontage-'+short;working=set(bpy.data.collections['york Working'].all_objects);targets=[o for o in working if o.type=='MESH' and o.get('asset_group')==asset];support=[o for o in working if o.type=='MESH'and o.get('source_node')=='building-086'];assert targets and support;manifest=json.loads((V/short/'views.json').read_text());dest=O/short;dest.mkdir();camera=bpy.data.objects.new('House context camera',bpy.data.cameras.new('House context camera'));scene.collection.objects.link(camera);scene.camera=camera;camera.data.type='ORTHO';camera.data.clip_start=.01;camera.data.clip_end=1000000;scene.render.resolution_percentage=100;scene.render.resolution_x=384;scene.render.resolution_y=512;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.film_transparent=True;scene.render.threads_mode='FIXED';scene.render.threads=2
 if scene.render.engine=='CYCLES':scene.cycles.samples=16
 original_visibility={o.name:o.hide_render for o in working};object_evidence=[]
 for obj in targets:
  obj.data.calc_loop_triangles();world=[obj.matrix_world@v.co for v in obj.data.vertices];object_evidence.append({'object':obj.name,'source_node':obj.get('source_node'),'world_bounds':[[min(v[i]for v in world),max(v[i]for v in world)]for i in range(3)],'vertices':[[float(x)for x in p]for p in world],'faces':[list(p.vertices)for p in obj.data.polygons]})
 views=[]
 for mode,index in [('neighbors-original-camera',0),('terrain-support-original-camera',0),('terrain-support-side',1)]:
  for o in scene.objects:
   if o.type=='MESH':o.hide_render=(o not in working or original_visibility.get(o.name,True)) if mode.startswith('neighbors') else o not in targets+support
  view=manifest['views'][index];camera.matrix_world=Matrix(view['camera_matrix_world']);camera.data.ortho_scale=view['ortho_scale']*1.15;scene.render.filepath=str(dest/(mode+'.png'));bpy.context.view_layer.update();bpy.ops.render.render(write_still=True);views.append({'mode':mode,'camera_index':index,'scale_multiplier':1.15})
 raycheck=None
 if short=='red-roof-house':
  view=manifest['views'][6];mat=Matrix(view['camera_matrix_world']);scale=view['ortho_scale'];w,h=384,512;verts=[];triangles=[];owners=[]
  for obj in targets:
   offset=len(verts);verts.extend(obj.matrix_world@v.co for v in obj.data.vertices)
   for tri in obj.data.loop_triangles:triangles.append(tuple(offset+i for i in tri.vertices));owners.append({'object':obj.name,'source_node':obj.get('source_node'),'polygon':tri.polygon_index})
  tree=BVHTree.FromPolygons(verts,triangles,all_triangles=True);hits=[]
  for x,y in [(220,110),(230,120),(235,130),(240,135),(225,125)]:
   origin=mat@Vector(((x+.5-w/2)/h*scale,(h/2-y-.5)/h*scale,10000));direction=mat.to_3x3()@Vector((0,0,-1));loc,normal,face,distance=tree.ray_cast(origin,direction,200000)
   hits.append({'pixel':[x,y],'hit':owners[face] if face is not None else None,'position':list(loc)if loc else None})
  raycheck={'view':6,'dark_dormer_patch_samples':hits}
 rows.append({'asset':asset,'objects':object_evidence,'support_objects':[o.name for o in support],'views':views,'ray_check':raycheck});(O/'report.json').write_text(json.dumps({'status':'CONTEXT_RENDERED_PENDING_VISUAL_REVIEW','saved_model_sha256':sha,'rows':rows,'scope':'Neighbor views retain saved scene visibility. Terrain-support views isolate target plus actual086 support; they are diagnostic cutaways, not full-map appearance.','canonical_writes':False},indent=2)+'\n')

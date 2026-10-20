"""Render the saved corrected frame0 model, with original camera first."""
from pathlib import Path
import argparse,json,sys,math,hashlib,struct
ROOT=Path(__file__).resolve().parents[3];D=ROOT/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1'
p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True,type=Path);p.add_argument('--candidate',required=True);p.add_argument('--projected',action='store_true');p.add_argument('--review-directory');args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);O=D/args.candidate;report=json.loads((O/'saved-contact-report.json').read_text());assert report['status']=='SAVED_CONTACT_PASS_REQUIRES_VISUAL_REVIEW';scope=report.get('pose_scope','transition-frame0');model=O/report.get('model_file',f'{scope}-candidate.glb');assert hashlib.sha256(model.read_bytes()).hexdigest()==report['model_sha256'];
if args.projected:
 model=O/f'source-projection/{scope}-projected.glb';receipt=json.loads((O/'source-projection/saved-projection-receipt.json').read_text());assert hashlib.sha256(model.read_bytes()).hexdigest()==receipt['files'][model.name]
out=O/(args.review_directory or ('saved-projected-review'if args.projected else 'saved-review'));out.mkdir(exist_ok=True);sys.path.insert(0,str(ROOT/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=args.shared_pool)
try:
 import bpy
 from mathutils import Vector
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model));bpy.context.view_layer.update();objects=[o for o in bpy.data.objects if o.type=='MESH'];assert len(objects)==10
 for i,o in enumerate(objects):o.color=[(.74,.43,.25,1),(.63,.55,.31,1),(.8,.67,.42,1)][i%3]
 # Frozen earlier endpoint origin and framing make before/after directions stable.
 raw=(D/'root-endpoint-input-oct20-v1/source-fit-v1/initial-candidate.glb').read_bytes();n=struct.unpack_from('<I',raw,12)[0];old_doc=json.loads(raw[20:20+n]);old=json.loads((D/'root-endpoint-input-oct20-v1/source-fit-v1/fit.json').read_text())['poses'];center_game=[sum(q['center'][i]for q in old)/10+old_doc['nodes'][10]['translation'][i]for i in range(3)];center=Vector((center_game[0],-center_game[2],center_game[1]))
 sc=bpy.context.scene;camdata=bpy.data.cameras.new('Original art camera first');cam=bpy.data.objects.new(camdata.name,camdata);sc.collection.objects.link(cam);sc.camera=cam;camdata.type='ORTHO';camdata.ortho_scale=220;sc.world=bpy.data.worlds.new('Contrasting blue review world');sc.world.color=(.015,.045,.095);sc.world.use_nodes=True;sc.world.node_tree.nodes['Background'].inputs['Color'].default_value=(.015,.045,.095,1);sc.world.node_tree.nodes['Background'].inputs['Strength'].default_value=1;sc.render.engine='BLENDER_EEVEE'if args.projected else'BLENDER_WORKBENCH';sc.view_settings.view_transform='Standard';sc.view_settings.look='None';sc.view_settings.exposure=0;sc.view_settings.gamma=1;sc.display.shading.light='STUDIO';sc.display.shading.color_type='OBJECT';sc.display.shading.show_shadows=True;sc.display.shading.show_cavity=True;sc.display.shading.background_type='WORLD';sc.render.resolution_x=640;sc.render.resolution_y=540;sc.render.resolution_percentage=100;sc.render.image_settings.file_format='PNG';rows=[]
 def camera(angle,elevation):
  a=math.radians(angle);e=math.radians(elevation);ray=Vector([math.sin(a)*math.cos(e),-math.cos(a)*math.cos(e),math.sin(e)]);cam.location=center+ray*900;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler()
 for i,(angle,elevation) in enumerate([(0,35),(90,35),(180,35),(270,35),(45,20),(135,20),(225,20),(315,20)]):
  camera(angle,elevation);name=f'solid-{i}.png';sc.render.filepath=str(out/name);bpy.ops.render.render(write_still=True);rows.append({'view':i,'angle':angle,'elevation':elevation,'image':name})
 if args.projected:
  import numpy as np
  from scipy.spatial import cKDTree
  base=json.loads((D.parent/'physical-trap-motion-oct13-v1/baseline/log-applied-geometry.json').read_text())['bodies'];fit=json.loads((O/'fit.json').read_text());binding=-np.array(old_doc['nodes'][10]['translation']);errors=[]
  for obj in objects:
   i=int(obj.name.rsplit(' ',1)[1]);q=fit['poses'][i];v=(np.array(base[i]['vertices'])-base[i]['center'])@np.array(q['rotation']).T+q['center']-binding;expected=np.column_stack([v[:,0],-v[:,2],v[:,1]]);actual=np.array([obj.matrix_world@vert.co for vert in obj.data.vertices]);errors.append(float(max(cKDTree(actual).query(expected)[0].max(),cKDTree(expected).query(actual)[0].max())))
  assert max(errors)<.001,errors
  (out/'saved-geometry-readback.json').write_text(json.dumps({'maximum_vertex_error':max(errors),'per_body_errors':errors,'source_projection_does_not_change_geometry':True},indent=2)+'\n')
  point=np.array([518,0,559.5/math.sin(math.radians(35))])-binding;native_center=Vector([point[0],-point[2],point[1]]);ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=native_center+ray*900;cam.rotation_euler=(native_center-cam.location).to_track_quat('-Z','Y').to_euler();camdata.ortho_scale=237;sc.render.resolution_x=256;sc.render.resolution_y=237;sc.render.film_transparent=True;sc.render.filepath=str(out/'native-exact.png');bpy.ops.render.render(write_still=True)
  camdata.ortho_scale=220;sc.render.resolution_x=640;sc.render.resolution_y=540;sc.render.film_transparent=False
 camera(0,35);bpy.ops.file.pack_all();blend=O/('source-projection/review-editable.blend'if args.projected else f'{scope}-editable.blend');bpy.ops.wm.save_as_mainfile(filepath=str(blend));(out/'review.json').write_text(json.dumps({'status':'PRIVATE_GEOMETRY_REVIEW_NOT_APPROVAL','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'editable_sha256':hashlib.sha256(blend.read_bytes()).hexdigest(),'views':rows,'source_view':0,'limits':[f'{scope} only; other poses not represented.','Native source projection with neutral unknown surfaces; no synthesis or appearance approval.'if args.projected else'Solid geometry views; retained terminal materials are diagnostic, not new source projection.','Source comparison and visible-end evidence accompany this packet; no motion approval.']},indent=2)+'\n')
finally:render_slots.release()

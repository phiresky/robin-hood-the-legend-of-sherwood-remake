"""Focused saved-model solid/source-camera inspection for new pile hypotheses."""
from pathlib import Path
import argparse,sys,json,math,hashlib
R=Path(__file__).resolve().parents[3];D=R/'level-editor/work/active/croisement02/log-trap-completion-oct13-v1';p=argparse.ArgumentParser();p.add_argument('--shared-pool',required=True);p.add_argument('--candidate',required=True);p.add_argument('--full-review',action='store_true');args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);out=D/args.candidate;model=out/'model.glb';assert model.exists();review=out/'focused-saved-review';review.mkdir(exist_ok=True);sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory=args.shared_pool)
try:
 import bpy
 from mathutils import Vector
 from bpy_extras.object_utils import world_to_camera_view
 bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model));bpy.context.view_layer.update();meshes=[o for o in bpy.data.objects if o.type=='MESH'];fit=json.loads((out/'fit.json').read_text());assert len(meshes)==fit['body_count'];vertices=[o.matrix_world@v.co for o in meshes for v in o.data.vertices];center=sum(vertices,Vector())/len(vertices);sc=bpy.context.scene;camdata=bpy.data.cameras.new('Original art camera');cam=bpy.data.objects.new(camdata.name,camdata);sc.collection.objects.link(cam);sc.camera=cam;camdata.type='ORTHO';camdata.ortho_scale=220;sc.world=bpy.data.worlds.new('Contrasting navy');sc.world.color=(.015,.045,.095);sc.render.engine='BLENDER_WORKBENCH';sc.display.shading.color_type='OBJECT';sc.display.shading.background_type='WORLD';sc.display.shading.light='STUDIO';sc.display.shading.show_cavity=True;sc.view_settings.view_transform='Standard';sc.render.resolution_x=640;sc.render.resolution_y=540;sc.render.resolution_percentage=100;sc.render.image_settings.file_format='PNG'
 for i,o in enumerate(meshes):o.color=[(.68,.48,.28,1),(.74,.62,.40,1),(.58,.49,.32,1)][i%3]
 rows=[]
 for i,(angle,elev)in enumerate([(angle,35)for angle in range(0,360,45)]if args.full_review else[(0,35),(90,35),(180,35),(270,35)]):
  a,e=math.radians(angle),math.radians(elev);ray=Vector((math.sin(a)*math.cos(e),-math.cos(a)*math.cos(e),math.sin(e)));cam.location=center+ray*900;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();sc.render.filepath=str(review/f'solid-{i}.png');bpy.ops.render.render(write_still=True);rows.append(dict(image=f'solid-{i}.png',angle=angle,elevation=elev))
 S,C=math.sin(math.radians(35)),math.cos(math.radians(35));c=Vector((518,-559.5/S,0));cam.location=c+Vector((0,-C,S))*900;cam.rotation_euler=(c-cam.location).to_track_quat('-Z','Y').to_euler();camdata.ortho_scale=256;sc.render.resolution_x=256;sc.render.resolution_y=237;sc.render.film_transparent=True;bpy.context.view_layer.update();checks=[]
 for point in[(390,-441/S,0),(646,-678/S,0)]:
  uv=world_to_camera_view(sc,cam,Vector(point));checks.append([uv.x*256,(1-uv.y)*237])
 assert abs(checks[0][0])<.001 and abs(checks[0][1])<.001 and abs(checks[1][0]-256)<.001 and abs(checks[1][1]-237)<.001,checks
 sc.render.filepath=str(review/'native-solid.png');bpy.ops.render.render(write_still=True);bpy.ops.wm.save_as_mainfile(filepath=str(out/'geometry.blend'));(review/'review.json').write_text(json.dumps({'status':'FOCUSED_PRIVATE_GEOMETRY_DIAGNOSTIC','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'views':rows,'native_camera_corner_checks':checks,'limits':['Eight original-first geometry views; textures not yet approved.'if args.full_review else'Four focused views, not the complete approval packet.','Distinct source end and shaft ownership still require actual saved-material proof.','No texture synthesis or motion.']},indent=2)+'\n')
finally:render_slots.release()

"""Build an editable, endpoint-preserving split cabin panel for independent pose review."""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1';LIB=ROOT/'level-editor/library'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);dest=BASE/'south-cart/split-panel-construction-v1';assert not dest.exists();scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];binding=scope['family']['physical']['applied'][0];assert sha(LIB/binding['model'])==binding['model_sha256'];seam=json.loads((BASE/'south-cart/panel-hinge-hypothesis-v1/report.json').read_text());motion=json.loads((BASE/'south-cart/window-panel-motion-early-v2/manifest.json').read_text());assert shutil.disk_usage(ROOT).free>11*1024**3
 acquire(directory=args.pool)
 try:
  assert shutil.disk_usage(ROOT).free>11*1024**3
  import bpy,bmesh
  from mathutils import Matrix,Vector,Quaternion
  from PIL import Image
  bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;convert=Matrix(((1,0,0),(0,0,-1),(0,1,0)));bpy.ops.import_scene.gltf(filepath=str(LIB/binding['model']));scene.render.fps=25
  for o in scene.objects:
   if o.parent is None:o.location+=convert@Vector(binding['position'])
  bpy.context.view_layer.update();meshes=[o for o in scene.objects if o.type=='MESH']
  for o in meshes:world=o.matrix_world.copy();o.parent=None;o.matrix_world=world
  for o in list(scene.objects):
   if o.type!='MESH':bpy.data.objects.remove(o,do_unlink=True)
  panel=next(o for o in meshes if o.name=='Broken cabin panel');original_area=sum(p.area for p in panel.data.polygons);a,b=np.array(seam['seam_screen']);d=b-a;sin,cos=math.sin(math.radians(35)),math.cos(math.radians(35));normal=convert@Vector((-d[1],-d[0]*cos,d[0]*sin));world_point=convert@Vector(seam['hinge_world'][0]);parts=[];cut_counts=[]
  for side,name in [(False,'Window-bearing slab'),(True,'Adjacent plank section')]:
   obj=panel.copy();obj.data=panel.data.copy();scene.collection.objects.link(obj);obj.name=name;bm=bmesh.new();bm.from_mesh(obj.data);local_point=obj.matrix_world.inverted()@world_point;local_normal=obj.matrix_world.to_3x3().transposed()@normal;result=bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=.00001,plane_co=local_point,plane_no=local_normal,clear_inner=not side,clear_outer=side);cut=[e for e in result['geom_cut']if isinstance(e,bmesh.types.BMEdge)];cut_counts.append(len(cut));bm.to_mesh(obj.data);bm.free();obj.data.update();parts.append(obj)
  # Determine which side contains the aperture; never trust plane-side naming.
  aperture=convert@Vector((1048,0,0));test=Vector((1048,872));signed=d[0]*(test.y-a[1])-d[1]*(test.x-a[0]);assert signed>0
  assert len(parts[0].data.polygons)>0 and len(parts[1].data.polygons)>0
  split_area=sum(p.area for o in parts for p in o.data.polygons);assert abs(split_area-original_area)<.01,(split_area,original_area)
  bpy.data.objects.remove(panel,do_unlink=True);meshes=[o for o in scene.objects if o.type=='MESH'];pivot=convert@Vector(motion['pivot']);slab_names={'Window-bearing slab','Physical window frame','Window crossbar 0','Window crossbar 1'};groups={'Window slab rig':[o for o in meshes if o.name in slab_names],'Adjacent planks rig':[parts[1]],'Receiver and gear rig':[o for o in meshes if o.name not in slab_names and o!=parts[1]]};rigs={}
  for name,objects in groups.items():
   rig=bpy.data.objects.new(name,None);scene.collection.objects.link(rig);rig.location=pivot;rigs[name]=rig
   for obj in objects:world=obj.matrix_world.copy();obj.parent=rig;obj.matrix_world=world;obj['source_endpoint_model_sha256']=binding['model_sha256']
  # Both panel sections retain the existing failed whole-panel motion for the control render.
  # The independent rig is deliberately not assigned the rejected photometric hinge.
  for name in ['Window slab rig','Adjacent planks rig']:
   rig=rigs[name];rig.rotation_mode='QUATERNION'
   for key in motion['keys']:
    rig.location=convert@Vector(key['translation']);q=Quaternion((key['rotation'][3],*key['rotation'][:3]));rig.rotation_quaternion=(convert@q.to_matrix()@convert.inverted()).to_quaternion();frame=key['native_frame'];rig.keyframe_insert('location',frame=frame);rig.keyframe_insert('rotation_quaternion',frame=frame)
   for curve in rig.animation_data.action.layers[0].strips[0].channelbag(rig.animation_data.action_slot).fcurves:
    for key in curve.keyframe_points:key.interpolation='LINEAR'
  dest.mkdir();scene.frame_start=73;scene.frame_end=99;scene.frame_set(99);scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=scene.render.resolution_y=384;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.45,.5,.6,1)
  camera=bpy.data.cameras.new('Native source camera');camera.type='ORTHO';camera.ortho_scale=155;camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam;center=convert@Vector((1080,60,1630));cam.location=center+Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))))*3000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler()
  neutral=bpy.data.materials.new('Diagnostic gray');neutral.diffuse_color=(.45,.47,.5,1);scene.view_layers[0].material_override=neutral
  for frame in [73,76,99]:
   scene.frame_set(frame);scene.render.filepath=str(dest/f'assembly-control-{frame}.png');bpy.ops.render.render(write_still=True)
  scene.frame_set(99);scene.view_layers[0].material_override=None;bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True)
  report=dict(status='PRIVATE editable split construction; unqualified control motion retained',model_sha256=sha(dest/'model.blend'),source_model_sha256=binding['model_sha256'],original_surface_area=original_area,split_surface_area=split_area,area_error=abs(split_area-original_area),cut_edge_counts=cut_counts,parts=[dict(name=o.name,vertices=len(o.data.vertices),polygons=len(o.data.polygons))for o in parts],limits=['Split line inferred; physical seam not established.','New cut boundaries are open; not watertight final timber construction.','Both panel rigs currently follow failed whole-panel control motion, not an accepted split motion.','Receiver/gear frozen at endpoint in control renders; early poses/contact not claimed.','No approved asset or gear candidate modified.']);(dest/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
 finally:release()
if __name__=='__main__':main()

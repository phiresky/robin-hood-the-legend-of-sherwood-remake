"""Build and review the source-qualified coherent initial running-gear proposal."""
import argparse,hashlib,json,math,sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
DEST=BASE/'south-cart/coherent-running-gear-v4'
LIB=ROOT/'level-editor/library'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--pool',required=True);args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
 proposal=json.loads((DEST/'proposal.json').read_text());proposal_sha=sha(DEST/'proposal.json');visibility=json.loads((DEST/'source-visibility.json').read_text());assert visibility['baseline_receiver_owned_pixels_covered']==0
 scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];first=scope['family']['physical']['initial'][0];last=scope['family']['physical']['applied'][0]
 for binding in (first,last):assert sha(LIB/binding['model'])==binding['model_sha256']
 assert len(proposal['bearing_moves'])==4 and len(proposal['import_nodes'])==10
 acquire(directory=args.pool)
 try:
  import bpy
  from mathutils import Matrix,Vector
  from PIL import Image
  assert sha(DEST/'proposal.json')==proposal_sha
  for binding in (first,last):assert sha(LIB/binding['model'])==binding['model_sha256']
  bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25;dest=DEST/'review-v1';dest.mkdir(exist_ok=False)
  convert=Matrix(((1,0,0),(0,0,-1),(0,1,0)))
  def import_world(binding):
   before=set(scene.objects);bpy.ops.import_scene.gltf(filepath=str(LIB/binding['model']));added=set(scene.objects)-before
   for obj in added:
    if obj.parent is None:obj.location+=convert@Vector(binding['position'])
   bpy.context.view_layer.update();meshes={obj.name:obj for obj in added if obj.type=='MESH'}
   for obj in meshes.values():world=obj.matrix_world.copy();obj.parent=None;obj.matrix_world=world
   for obj in added:
    if obj.type!='MESH':bpy.data.objects.remove(obj,do_unlink=True)
   bpy.context.view_layer.update();return meshes
  initial=import_world(first);wreck=import_world(last);assert len(initial)==29 and len(wreck)==30
  def signature(obj):return hashlib.sha256(np.array([v.co[:]for v in obj.data.vertices],dtype='<f8').tobytes()+json.dumps([list(f.vertices)for f in obj.data.polygons]).encode()).hexdigest()
  signatures={obj.name:signature(obj)for obj in list(initial.values())+list(wreck.values())}
  move=convert@Vector(proposal['cabin_view_ray_translation']);bearing={row['node']:convert@Vector(row['translation'])for row in proposal['bearing_moves']};objects=[]
  for name,obj in initial.items():
   if name.startswith(('Wheel rim ','Hub and spokes '))or name in ('Axle 0','Axle 1'):bpy.data.objects.remove(obj,do_unlink=True);continue
   obj.matrix_world.translation+=bearing.get(name,move);objects.append(obj)
  transform=(convert@Matrix(proposal['rotation'])@convert.inverted()).to_4x4();transform.translation=convert@Vector(proposal['translation'])
  for name,obj in wreck.items():
   if name not in proposal['import_nodes']:bpy.data.objects.remove(obj,do_unlink=True);continue
   obj.matrix_world=transform@obj.matrix_world;objects.append(obj)
  bpy.context.view_layer.update();assert len(objects)==29 and all(signature(obj)==signatures[obj.name]for obj in objects)
  for obj in objects:obj['private_geometry_proposal']='Coherent cart running gear; initial inferred geometry revised';obj['source_proposal_sha256']=proposal_sha
  scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.view_settings.view_transform='Standard';scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.render.resolution_x=scene.render.resolution_y=384
  world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.4,.45,.55,1)
  gray=bpy.data.materials.new('Private solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.45,.47,.5,1);scene.view_layers[0].material_override=gray
  camera=bpy.data.cameras.new('Native-first camera');camera.type='ORTHO';camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam
  vertices=[obj.matrix_world@Vector(p)for obj in objects for p in obj.bound_box];lo=Vector(tuple(min(p[i]for p in vertices)for i in range(3)));hi=Vector(tuple(max(p[i]for p in vertices)for i in range(3)));center=(lo+hi)/2;camera.ortho_scale=(hi-lo).length*1.12;sheet=Image.new('RGB',(1536,768),(15,25,43))
  for i in range(9):
   angle=(i if i<8 else 2)*math.tau/8;elevation=math.radians(35 if i<8 else -15);direction=Vector((math.sin(angle)*math.cos(elevation),-math.cos(angle)*math.cos(elevation),math.sin(elevation)));cam.location=center+direction*3000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(dest/(f'solid-{i}.png'if i<8 else'underside-contact.png'));bpy.ops.render.render(write_still=True)
   if i<8:
    im=Image.open(scene.render.filepath);sheet.paste(im,((i%4)*384,(i//4)*384),im)
  sheet.save(dest/'solid-eight.png');scene.view_layers[0].material_override=None;bpy.ops.file.pack_all();assert all(im.packed_file or im.source!='FILE'for im in bpy.data.images)
  root=bpy.data.objects.new('Private coherent cart reusable origin',None);scene.collection.objects.link(root)
  for obj in objects:world=obj.matrix_world.copy();obj.parent=root;obj.matrix_world=world
  root.location=-(convert@Vector(first['position']));bpy.ops.object.select_all(action='DESELECT')
  for obj in [root]+objects:obj.select_set(True)
  bpy.context.view_layer.objects.active=root;bpy.ops.export_scene.gltf(filepath=str(dest/'candidate.glb'),export_format='GLB',use_selection=True,export_animations=False,export_extras=True)
  root.location=(0,0,0);bpy.context.view_layer.update();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True)
  assert all(signature(obj)==signatures[obj.name]for obj in objects)
  (dest/'manifest.json').write_text(json.dumps(dict(status='PRIVATE coherent initial geometry review; breakup and source phase appearance incomplete',proposal_sha256=proposal_sha,source_models=[first['model_sha256'],last['model_sha256']],model_sha256=sha(dest/'candidate.glb'),editable_sha256=sha(dest/'model.blend'),position=first['position'],source_camera_first=True,mesh_count=len(objects),mesh_geometry_unchanged=True,limits=proposal['limits']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

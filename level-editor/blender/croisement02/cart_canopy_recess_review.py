"""Saved-GLB review of a private endpoint canopy correction, original view first."""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1';LIB=ROOT/'level-editor/library'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--folder',default='canopy-recess-candidate-v7');args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);folder=BASE/'south-cart'/args.folder;m=json.loads((folder/'manifest.json').read_text());model=folder/'candidate.glb';assert sha(model)==m['model_sha256'];audit=json.loads((folder/'independent-contact-audit.json').read_text());assert audit['model_sha256']==m['model_sha256']and audit['pass_selected_pairs'];assert shutil.disk_usage(ROOT).free>10*1024**3;acquire(directory=args.pool)
 try:
  assert sha(model)==m['model_sha256']and shutil.disk_usage(ROOT).free>10*1024**3
  import bpy
  from mathutils import Matrix,Vector
  from PIL import Image,ImageDraw
  bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;bpy.ops.import_scene.gltf(filepath=str(model));convert=Matrix(((1,0,0),(0,0,-1),(0,1,0)))
  for obj in scene.objects:
   if obj.parent is None:obj.location+=convert@Vector(m['position'])
  bpy.context.view_layer.update();vertices=[o.matrix_world@v.co for o in scene.objects if o.type=='MESH'for v in o.data.vertices];lo=Vector([min(v[i]for v in vertices)for i in range(3)]);hi=Vector([max(v[i]for v in vertices)for i in range(3)]);center=(lo+hi)*.5;assert lo.z>=-.001
  dest=folder/'review-v1';dest.mkdir(exist_ok=False);scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=500;scene.render.resolution_y=540;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.45,.5,.6,1);gray=bpy.data.materials.new('Diagnostic solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.45,.47,.5,1);sun=bpy.data.lights.new('Shape light','SUN');sun.energy=1.5;sunob=bpy.data.objects.new(sun.name,sun);scene.collection.objects.link(sunob);sunob.rotation_euler=(math.radians(28),math.radians(-22),math.radians(-25));camera=bpy.data.cameras.new('Review camera');camera.type='ORTHO';camera.ortho_scale=270;camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam;sin,cos=math.sin(math.radians(35)),math.cos(math.radians(35));sheets={k:Image.new('RGB',(2000,1120),(18,27,43))for k in ['solid','textured']};pins={}
  for i in range(8):
   angle=math.radians(i*45);target=Vector((1105,-845/sin,0))if i==0 else center;cam.location=target+Vector((math.sin(angle)*cos,-math.cos(angle)*cos,sin))*3000;cam.rotation_euler=(target-cam.location).to_track_quat('-Z','Y').to_euler()
   for mode in ['textured','solid']:
    scene.view_layers[0].material_override=gray if mode=='solid'else None;path=dest/f'view-{i}-{mode}.png';scene.render.filepath=str(path);bpy.ops.render.render(write_still=True);im=Image.open(path).convert('RGBA');bg=Image.new('RGB',im.size,(18,27,43));bg.paste(im,mask=im.getchannel('A'));x=i%4*500;y=i//4*560;sheets[mode].paste(bg,(x,y+20));ImageDraw.Draw(sheets[mode]).text((x+3,y+3),'Original art camera'if i==0 else f'Orbit {i*45} degrees',fill='white');pins[path.name]=sha(path)
  for mode,sheet in sheets.items():sheet.save(dest/f'eight-{mode}.png');pins[f'eight-{mode}.png']=sha(dest/f'eight-{mode}.png')
  scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());canvas=Image.new('RGBA',(1792,1152))
  for owner in contract['native']['elements']:
   if owner['id']not in scope['family']['element_ids']:continue
   frame=owner['frames'][-1];path=LIB/frame['path'];assert sha(path)==frame['sha256'];canvas.alpha_composite(Image.open(path).convert('RGBA'),tuple(a+b for a,b in zip(owner['display_position'],frame['offset'])))
  source=canvas.crop((980,710,1230,980)).resize((500,540),Image.Resampling.NEAREST);comparison=Image.new('RGB',(1500,560),(18,27,43));comparison.paste(source,(0,20),source)
  for col,mode in [(1,'textured'),(2,'solid')]:im=Image.open(dest/f'view-0-{mode}.png').convert('RGBA');comparison.paste(im,(col*500,20),im)
  for col,label in enumerate(['Native composite, owners31/32/33','Saved endpoint texture','Saved endpoint solid']):ImageDraw.Draw(comparison).text((col*500+3,3),label,fill='white')
  comparison.save(dest/'native-comparison.png');scene.view_layers[0].material_override=None;bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True);(dest/'manifest.json').write_text(json.dumps(dict(status='PRIVATE pending personal review and user geometry approval',model_sha256=m['model_sha256'],editable_sha256=sha(dest/'model.blend'),first_view_original_camera=True,ground_minimum=float(lo.z),pins=pins,source_comparison_sha256=sha(dest/'native-comparison.png')),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

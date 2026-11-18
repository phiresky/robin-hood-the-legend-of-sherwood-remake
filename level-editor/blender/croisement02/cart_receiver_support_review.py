"""Render a saved receiver hypothesis from the exact source camera before judging motion."""
import argparse,hashlib,json,math,shutil,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1';LIB=ROOT/'level-editor/library'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);p.add_argument('--folder',default='receiver-subframe-support-v3');p.add_argument('--frames',default='64,73,76,84,99');args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);folder=BASE/'south-cart'/args.folder;manifest=json.loads((folder/'manifest.json').read_text());model=folder/'candidate.glb';assert sha(model)==manifest['model_sha256'];scope=json.loads((BASE/'inputs/cart-scoped-inputs.json').read_text())['rows'][0];contract=json.loads((LIB/scope['contract']['path']).read_text());owner=next(o for o in contract['native']['elements']if o['id']=='target31');frames=[int(f)for f in args.frames.split(',')]
 for frame in frames:assert sha(LIB/owner['frames'][frame]['path'])==owner['frames'][frame]['sha256']
 assert shutil.disk_usage(ROOT).free>11*1024**3;acquire(directory=args.pool)
 try:
  assert shutil.disk_usage(ROOT).free>11*1024**3 and sha(model)==manifest['model_sha256']
  import bpy
  from mathutils import Matrix,Vector
  from PIL import Image,ImageDraw,ImageFilter
  import numpy as np
  bpy.ops.wm.read_factory_settings(use_empty=True);scene=bpy.context.scene;scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(model));convert=Matrix(((1,0,0),(0,0,-1),(0,1,0)))
  assert len([obj for obj in scene.objects if obj.type=='MESH'])==len(manifest['parts']), 'Review imports extra mesh nodes; prune unreachable nodes before rendering'
  for obj in scene.objects:
   if obj.parent is None:obj.location+=convert@Vector(manifest['position'])
  rig=next(o for o in scene.objects if o.name==manifest['clip']);scene.frame_set(0);bpy.context.view_layer.update();assert (rig.matrix_world.translation-convert@Vector(manifest['keys'][0]['translation'])).length<.001
  dest=folder/'review-v2';dest.mkdir(exist_ok=False);scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_x=500;scene.render.resolution_y=540;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.view_settings.view_transform='Standard';world=bpy.data.worlds.new('Review world');scene.world=world;world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.45,.5,.6,1);gray=bpy.data.materials.new('Diagnostic solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.45,.47,.5,1);scene.view_layers[0].material_override=gray
  box=(980,710,1230,980);center_screen=((box[0]+box[2])/2,(box[1]+box[3])/2);sin,cos=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((center_screen[0],-center_screen[1]/sin,0));camera=bpy.data.cameras.new('Exact native camera');camera.type='ORTHO';camera.ortho_scale=270;camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam;cam.location=center+Vector((0,-cos,sin))*3000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();sheet=Image.new('RGB',(1500,565*len(frames)),(18,27,43));check=[]
  for row,frame in enumerate(frames):
   key=next(k for k in manifest['keys']if k['native_frame']==frame);scene.frame_set(key['local_tick']);bpy.context.view_layer.update();assert (rig.matrix_world.translation-convert@Vector(key['translation'])).length<.001;scene.render.filepath=str(dest/f'body-{frame}.png');bpy.ops.render.render(write_still=True);render=Image.open(scene.render.filepath).convert('RGBA');solid=Image.new('RGB',render.size,(18,27,43));solid.paste(render,mask=render.getchannel('A'));f=owner['frames'][frame];im=Image.open(LIB/f['path']).convert('RGBA');canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(im,tuple(np.array(owner['display_position'])+f['offset']));
   if frame == 99:
    # The final wreck is split across three native owners. Owner31 alone omits wheels.
    canvas=Image.new('RGBA',(1792,1152))
    for element in contract['native']['elements']:
     if element['id'] not in scope['family']['element_ids']:continue
     final=element['frames'][-1];assert sha(LIB/final['path'])==final['sha256'];canvas.alpha_composite(Image.open(LIB/final['path']).convert('RGBA'),tuple(np.array(element['display_position'])+final['offset']))
   source=canvas.crop(box).resize((500,540),Image.Resampling.NEAREST);src=Image.new('RGB',source.size,(18,27,43));src.paste(source,mask=source.getchannel('A'));alpha=render.getchannel('A');edge=np.array(alpha)>np.array(alpha.filter(ImageFilter.MinFilter(3)));overlay=np.array(src);overlay[edge]=(40,255,170)
   for col,image in enumerate([src,solid,Image.fromarray(overlay)]):sheet.paste(image,(col*500,row*565+25));ImageDraw.Draw(sheet).text((col*500+4,row*565+4),f"{frame}: {['source','saved receiver solid','receiver boundary'][col]}",fill='white')
   world_vertices=[obj.matrix_world@v.co for obj in scene.objects if obj.type=='MESH'for v in obj.data.vertices];check.append(dict(native_frame=frame,minimum_blender_z=min(v.z for v in world_vertices),rig_translation_error=(rig.matrix_world.translation-convert@Vector(key['translation'])).length))
  sheet.save(dest/'source-solid-boundary.png');scene.frame_set(35);scene.view_layers[0].material_override=None;bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True);report=dict(status='PRIVATE actual saved-model source review; fidelity decision pending',model_sha256=manifest['model_sha256'],editable_sha256=sha(dest/'model.blend'),source_camera_box=box,source_camera_first=True,checks=check,limits=manifest['limits']);(dest/'manifest.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
 finally:release()
if __name__=='__main__':main()

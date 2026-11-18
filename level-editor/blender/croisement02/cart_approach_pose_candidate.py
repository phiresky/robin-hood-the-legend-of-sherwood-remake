"""Bind surveyed screen trajectories to frozen cart bodies as private depth hypotheses."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
BASE=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1'
WORK=ROOT/'level-editor/work/active/croisement02'
INPUTS={
 'south-cart':('restart4-south-cart-texture/approved-fill-v1/experiment/approved-model.blend','bfb1c16997ee4ae88bae7a5633ee93013e0bbd340ca3c9ecb7507fb034f9d079',[1112.5484008789062,-1566.475341796875,39.570799827575684]),
 'north-cart':('restart2-textures/batch-v6-texture-approval-v1/croisement02-north-cart-initial-physical/00-worker.blend','9a567373ffe6fec64f13f2060702203914cd92c3e2e527847ed005d8b9d39588',[1330,-471.82884216308594,53.850616335868835]),
}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
 for family,(path,h,_)in INPUTS.items():
  assert sha(WORK/path)==h
  proposal=json.loads((BASE/family/'approach-pose-proposal.json').read_text());assert [r['tick']for r in proposal['samples']]==list(range(61))
 acquire(directory=args.pool)
 try:
  import bpy
  from mathutils import Vector
  from PIL import Image
  for family,(path,h,anchor)in INPUTS.items():
   proposal=json.loads((BASE/family/'approach-pose-proposal.json').read_text());dest=BASE/family/'approach-candidate-v1';dest.mkdir(exist_ok=False)
   bpy.ops.wm.open_mainfile(filepath=str(WORK/path));scene=bpy.context.scene;meshes=[o for o in scene.objects if o.type=='MESH'];assert meshes
   def signature():return sha_bytes(json.dumps([[o.name,[[float(x)for x in v.co]for v in o.data.vertices],[list(p.vertices)for p in o.data.polygons]]for o in sorted(meshes,key=lambda o:o.name)],separators=(',',':')).encode())
   before=signature();missing=[im.filepath for im in bpy.data.images if im.source=='FILE'and not im.packed_file and not Path(bpy.path.abspath(im.filepath)).is_file()]
   if missing:raise RuntimeError('Unpacked image dependencies missing: '+str(missing))
   root=bpy.data.objects.new('Private cart approach clock',None);scene.collection.objects.link(root)
   for o in meshes:
    world=o.matrix_world.copy();o.parent=root;o.matrix_world=world;o.hide_render=False
   scene.render.fps=25;scene.frame_start=1;scene.frame_end=61
   for row in proposal['samples']:
    root.location=row['translation_blender'];root.keyframe_insert('location',frame=row['tick']+1)
   action=root.animation_data.action;action.name='Private source-surveyed cart approach'
   for layer in action.layers:
    for strip in layer.strips:
     for slot in action.slots:
      bag=strip.channelbag(slot)
      if bag:
       for curve in bag.fcurves:
        for key in curve.keyframe_points:key.interpolation='LINEAR'
   scene.frame_set(1);bpy.context.view_layer.update();assert signature()==before
   scene.render.engine='CYCLES';scene.cycles.samples=8;scene.cycles.use_denoising=False;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.view_settings.view_transform='Standard';scene.render.film_transparent=True;scene.render.image_settings.color_mode='RGBA';scene.render.resolution_x=scene.render.resolution_y=320
   gray=bpy.data.materials.new('Private approach solid');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.45,.47,.5,1);scene.view_layers[0].material_override=gray
   if scene.world is None:scene.world=bpy.data.worlds.new('Review world')
   scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.12,.16,.22,1)
   camera=bpy.data.cameras.new('Native-first approach camera');camera.type='ORTHO';camera.clip_end=10000;cam=bpy.data.objects.new(camera.name,camera);scene.collection.objects.link(cam);scene.camera=cam
   vertices=[]
   for tick in [0,60]:
    scene.frame_set(tick+1);bpy.context.view_layer.update();vertices.extend(o.matrix_world@Vector(p)for o in meshes for p in o.bound_box)
   lo=Vector(tuple(min(p[i]for p in vertices)for i in range(3)));hi=Vector(tuple(max(p[i]for p in vertices)for i in range(3)));center=(lo+hi)/2;camera.ortho_scale=(hi-lo).length*1.15
   sheet=Image.new('RGB',(1280,640),(15,25,43));phase_sheet=Image.new('RGB',(960,320),(15,25,43));views=[]
   for i in range(8):
    angle=i*math.tau/8;direction=Vector((math.sin(angle)*math.cos(math.radians(35)),-math.cos(angle)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+direction*3000;cam.rotation_euler=(center-cam.location).to_track_quat('-Z','Y').to_euler();scene.frame_set(31);scene.render.filepath=str(dest/f'solid-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);sheet.paste(im,((i%4)*320,(i//4)*320),im);views.append({'index':i,'direction':list(direction)})
    if i==0:
     for k,t in enumerate([0,30,60]):
      scene.frame_set(t+1);scene.render.filepath=str(dest/f'native-solid-tick-{t}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);phase_sheet.paste(im,(k*320,0),im)
   sheet.save(dest/'solid-eight.png');phase_sheet.save(dest/'native-three-phases.png')
   scene.frame_set(1);scene.view_layers[0].material_override=None;bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'model.blend'),compress=True)
   assert sha(WORK/path)==h and signature()==before
   (dest/'manifest.json').write_text(json.dumps({'status':'PRIVATE APPROACH ONLY; not full cart motion or new approval','source_model_sha256':h,'model_sha256':sha(dest/'model.blend'),'pose_proposal_sha256':sha(BASE/family/'approach-pose-proposal.json'),'geometry_unchanged':True,'geometry_signature':before,'views':views,'object_names':[o.name for o in meshes],'ticks':[0,60],'limitations':['Horizontal translation is inferred from source-camera landmarks; source depth and evaluated terrain contact remain unresolved.','Wheel spin, suspension and body articulation are not represented.','Frame61 onward breakup and independent target handoffs are not represented.','North fore-platform/drawbar exclusions of initial approval remain; no whole-cart claim.','Endpoint textures retained; phase-specific source color needs separate ownership/bake validation.']},indent=2)+'\n')
 finally:release()
def sha_bytes(b):return hashlib.sha256(b).hexdigest()
if __name__=='__main__':main()

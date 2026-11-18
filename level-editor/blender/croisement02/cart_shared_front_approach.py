"""Source-tracked approach with rigid wheels and explicit lateral-slip limitation."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';src=base/'shared-front-assembly-v3-supports/candidate.blend';m=json.loads((src.parent/'manifest.json').read_text());assert hashlib.sha256(src.read_bytes()).hexdigest()==m['model_sha256'];proposal=json.loads((base/'approach-pose-proposal.json').read_text());out=base/'shared-wheel-approach-v1';out.mkdir(exist_ok=False);acquire(directory=a.pool)
 try:
  import bpy,numpy as np
  from mathutils import Vector,Quaternion,Matrix
  from PIL import Image
  bpy.ops.wm.open_mainfile(filepath=str(src));scene=bpy.context.scene;objects=[o for o in scene.objects if o.type=='MESH'];signature=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons]),separators=(',',':')).encode()).hexdigest();before={o.name:signature(o)for o in objects};root=bpy.data.objects.new('Source tracked cart approach',None);scene.collection.objects.link(root);u=Vector((.5,math.sqrt(3)/2,0));n=u.cross(Vector((0,0,1)));wheel_groups=[]
  for axle,radius in [(0,19.72279719558539),(76,22)]:
   for side in [-1,1]:
    wheel=scene.objects[f'Wheel rim {axle} {side}'];verts=np.array([list(wheel.matrix_world@v.co)for v in wheel.data.vertices]);center=Vector((verts.min(0)+verts.max(0))/2);pivot=bpy.data.objects.new(f'Rigid wheel pivot {axle} {side}',None);scene.collection.objects.link(pivot);pivot.location=center;pivot.rotation_mode='QUATERNION';pivot.parent=root;bpy.context.view_layer.update()
    for name in [f'Wheel rim {axle} {side}',f'Wheel hub and spokes {axle} {side}']:
     obj=scene.objects[name];world=obj.matrix_world.copy();obj.parent=pivot;obj.matrix_world=world
    wheel_groups.append((pivot,radius))
  for obj in objects:
   if obj.parent:continue
   world=obj.matrix_world.copy();obj.parent=root;obj.matrix_world=world
  keys=[]
  for row in proposal['samples']:
   tick=row['tick'];translation=Vector(row['translation_blender']);root.location=translation;root.keyframe_insert('location',frame=tick+1);longitudinal=translation.dot(u);lateral=translation.dot(n)
   for pivot,radius in wheel_groups:pivot.rotation_quaternion=Quaternion(n,-longitudinal/radius);pivot.keyframe_insert('rotation_quaternion',frame=tick+1)
   keys.append(dict(tick=tick,translation=list(translation),longitudinal_travel=longitudinal,lateral_slip=lateral))
  for action in bpy.data.actions:
   for layer in action.layers:
    for strip in layer.strips:
     for bag in strip.channelbags:
      for curve in bag.fcurves:
       for key in curve.keyframe_points:key.interpolation='LINEAR'
  scene.render.fps=25;scene.frame_start=1;scene.frame_end=61;scene.frame_set(1);bpy.context.view_layer.update();assert before=={o.name:signature(o)for o in objects};bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(out/'candidate.blend'),compress=True)
  allv=np.array([list(o.matrix_world@v.co)for o in objects for v in o.data.vertices]);center=Vector((allv.min(0)+allv.max(0))/2);ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));scene.camera.data.ortho_scale=240;scene.camera.data.clip_end=10000;scene.render.resolution_x=scene.render.resolution_y=400;scene.render.resolution_percentage=100;scene.render.film_transparent=True;rows=[]
  for tick in [0,15,30,45,60]:
   scene.frame_set(tick+1);target=center+Vector(keys[tick]['translation']);scene.camera.location=target+ray*1000;scene.camera.rotation_euler=(target-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.render.filepath=str(out/f'source-tick-{tick}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath).convert('RGBA');bg=Image.new('RGBA',im.size,'#122337');bg.alpha_composite(im);bg.convert('RGB').save(out/f'source-tick-{tick}-navy.png');minima={}
   bpy.context.view_layer.update()
   for obj in objects:
    if obj.name.startswith('Wheel rim'):minima[obj.name]=min((obj.matrix_world@v.co).z for v in obj.data.vertices)
   rows.append(dict(tick=tick,wheel_ground_minima=minima))
  (out/'manifest.json').write_text(json.dumps(dict(status='PRIVATE APPROACH0_TO60_ONLY; source and physical review pending',source_model_sha256=m['model_sha256'],model_sha256=hashlib.sha256((out/'candidate.blend').read_bytes()).hexdigest(),geometry_unchanged=True,keys=keys,sampled_contacts=rows,limits=['Body translation follows six native landmarks; wheel angular travel is inferred from longitudinal displacement.','Source path has nonzero lateral displacement relative to retained wheel planes. It is explicitly skidding, not pure no-slip rolling; steering/heading inference remains unresolved.','Fixed flat-ground convention only; current mission terrain and continuous collision audit pending.','No breakup61–99, no horse/harness target18, no final motion approval.','Spoke texture follows rigid geometry from initial appearance; per-phase native texture ownership not yet reconciled.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

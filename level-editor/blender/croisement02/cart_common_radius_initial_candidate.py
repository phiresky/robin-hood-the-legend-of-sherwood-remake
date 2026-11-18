"""Private common-radius initial front wheel hypothesis; no canonical or texture updates."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02';src=base/'restart2-textures/batch-v6-texture-approval-v1/croisement02-north-cart-initial-physical/00-worker.blend';assert hashlib.sha256(src.read_bytes()).hexdigest()=='9a567373ffe6fec64f13f2060702203914cd92c3e2e527847ed005d8b9d39588';out=base/'cart-motion-completion-oct13-v1/north-cart/common-radius-initial-candidate-v1';out.mkdir(exist_ok=False);acquire(directory=a.pool)
 try:
  import bpy
  from mathutils import Vector
  bpy.ops.wm.open_mainfile(filepath=str(src));scene=bpy.context.scene;names=['Wheel rim 0 1','Wheel hub and spokes 0 1'];signature=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[list(r)for r in o.matrix_world]),separators=(',',':')).encode()).hexdigest();others={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in names};old=Vector((1297.5089111328125,-439.3822326660156,22));radius=19.72279719558539;new=Vector((old.x,old.y,radius));normal=Vector((math.sqrt(3)/2,-.5,0))
  for name in names:
   o=scene.objects[name];inverse=o.matrix_world.inverted()
   for v in o.data.vertices:
    p=o.matrix_world@v.co;delta=p-old;axial=normal*delta.dot(normal);v.co=inverse@(new+(delta-axial)*(radius/22)+axial)
   o.data.update()
  assert others=={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in names};bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(out/'candidate.blend'),compress=True)
  camera=bpy.data.objects.new('Common wheel diagnostic camera',bpy.data.cameras.new('Common wheel diagnostic camera'));scene.collection.objects.link(camera);scene.camera=camera;camera.data.type='ORTHO';camera.data.ortho_scale=80;camera.data.clip_end=10000;ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));camera.location=new+ray*1000;camera.rotation_euler=(new-camera.location).to_track_quat('-Z','Y').to_euler();scene.render.resolution_x=scene.render.resolution_y=400;scene.render.resolution_percentage=100;scene.render.film_transparent=True;scene.render.filepath=str(out/'source-camera-context.png');bpy.ops.render.render(write_still=True)
  (out/'manifest.json').write_text(json.dumps(dict(status='PRIVATE COMMON RADIUS GEOMETRY HYPOTHESIS; reprojection pending',source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),model_sha256=hashlib.sha256((out/'candidate.blend').read_bytes()).hexdigest(),changed=names,other_meshes_preserved=len(others),radius=radius,world_center=list(new),limitations=['Only near front wheel changed; other three wheels unchanged.','Old material UV retained for diagnostic; regenerate projection before approval.','Same ground-contact convention, no new full terrain/collision certificate.','No new approval or state motion.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

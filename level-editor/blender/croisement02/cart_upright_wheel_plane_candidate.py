"""Private rigid-radius reconciliation candidate with unchanged surrounding cart geometry."""
import argparse,json,hashlib,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release

def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart';out=base/'upright-wheel-radius22-plane-candidate-v3';out.mkdir(exist_ok=False);acquire(directory=a.pool)
 try:
  import bpy,numpy as np
  from mathutils import Vector
  from PIL import Image,ImageDraw
  src=base/'box-geometry-candidate-v1/candidate.blend';assert hashlib.sha256(src.read_bytes()).hexdigest()=='22138d333cbc6ec9cc0fef450e45069812dbc847d4399624a9fdd61e445eb50e';bpy.ops.wm.open_mainfile(filepath=str(src));scene=bpy.context.scene
  names=['Near upright wheel rim','Near upright wheel spokes and hub'];signature=lambda o:hashlib.sha256(json.dumps(([list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],[list(r)for r in o.matrix_world]),separators=(',',':')).encode()).hexdigest();other={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in names};fit=json.loads((base/'wheel-rigid-fit-diagnostic-v1/fit.json').read_text())['fits'][1];anchor=Vector((1330,-471.828857421875,53.850616455078125));old=Vector((1320.6394510139792,-612.8104248046875,19.72279719558539));new=Vector((fit['center'][0],-(fit['center'][1]+22*math.cos(math.radians(35)))/math.sin(math.radians(35)),22));normal=Vector((math.sin(.8113042059988309),-math.cos(.8113042059988309),0));radius=22/19.72279719558539;pose=json.loads((base/'wheel-rigid-fit-diagnostic-v1/plane-pose-ambiguity.json').read_text())['poses'][0];new=Vector(pose['ground_contact_center']);newnormal=-Vector(pose['normal']);newu=Vector((-newnormal.y,newnormal.x,0)).normalized();newv=newnormal.cross(newu).normalized();oldu=Vector((math.cos(.8113042059988309),math.sin(.8113042059988309),0));oldv=Vector((0,0,1))
  for name in names:
   obj=scene.objects[name];inverse=obj.matrix_world.inverted()
   for v in obj.data.vertices:
    world=obj.matrix_world@v.co+anchor;delta=world-old;axial=normal*delta.dot(normal);v.co=inverse@(new+(newu*delta.dot(oldu)+newv*delta.dot(oldv))*radius+newnormal*delta.dot(normal)-anchor)
  assert other=={o.name:signature(o)for o in scene.objects if o.type=='MESH'and o.name not in names}
  j=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in j['native']['elements']if e['id']=='target17');f=e['frames'][99];source=ROOT/'level-editor/library'/f['path'];assert hashlib.sha256(source.read_bytes()).hexdigest()==f['sha256'];im=Image.open(source).convert('RGBA');origin=np.array(e['display_position'])+f['offset'];mask=Image.new('L',im.size);draw=ImageDraw.Draw(mask);trace=json.loads((base/'wheel-rigid-fit-diagnostic-v1/fit.json').read_text())['trace_points'];draw.polygon([tuple(np.array(p)-origin)for p in trace],fill=255);rgba=np.array(im);rgba[np.array(mask)==0,3]=0;Image.fromarray(rgba).save(out/'source-domain.png')
  sys.path.insert(0,str(Path(__file__).parent));from log_trap_state_candidate import material
  paint=material(out/'source-domain.png');gray=bpy.data.materials.new('Unobserved wheel surface');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.17,.17,.17,1);ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))))
  for name in names:
   o=scene.objects[name];o.data.update();o.data.materials.clear();o.data.materials.append(paint);o.data.materials.append(gray);uv=o.data.uv_layers.new(name='Reprojected native wheel');next(n for n in paint.node_tree.nodes if n.type=='UVMAP').uv_map=uv.name
   for face in o.data.polygons:
    normalworld=o.matrix_world.to_3x3().inverted().transposed()@face.normal;face.material_index=0 if normalworld.normalized().dot(ray)>.15 else 1
    for li in face.loop_indices:
     w=o.matrix_world@o.data.vertices[o.data.loops[li].vertex_index].co+anchor;x=w.x-origin[0];y=-w.y*math.sin(math.radians(35))-w.z*math.cos(math.radians(35))-origin[1];uv.data[li].uv=(x/f['width'],1-y/f['height'])
  bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(out/'candidate.blend'),compress=True)
  center=new-anchor;ray=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));scene.camera.location=center+ray*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler();scene.camera.data.ortho_scale=80;scene.render.resolution_x=scene.render.resolution_y=400;scene.render.film_transparent=True;scene.render.filepath=str(out/'source-camera-context.png');bpy.ops.render.render(write_still=True)
  j=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in j['native']['elements']if e['id']=='target17');f=e['frames'][99];im=Image.open(ROOT/'level-editor/library'/f['path']).convert('RGBA');origin=np.array(e['display_position'])+f['offset'];xy=np.array(fit['center']);box=tuple(np.rint(np.r_[xy-40-origin,xy+40-origin]).astype(int));im.crop(box).resize((400,400),Image.Resampling.NEAREST).save(out/'native-context.png')
  (out/'manifest.json').write_text(json.dumps(dict(status='PRIVATE GEOMETRY DIAGNOSTIC; source projection and full review pending',source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),model_sha256=hashlib.sha256((out/'candidate.blend').read_bytes()).hexdigest(),changed=names,other_meshes_preserved=len(other),radius=22,center_world=list(new),old_center_world=list(old),limitations=['Upright wheel only. Far/rear wheels remain unresolved.','Ground z=0 inferred from terminal convention, not mission terrain verification.','Wheel material reprojected from retained native ownership polygon; unknown faces gray. Polygon coverage and full view review still pending.','No approval or animation claimed.']),indent=2)+'\n')
 finally:release()
if __name__=='__main__':main()

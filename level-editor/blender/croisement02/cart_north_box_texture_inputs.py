"""Project approved box source and prepare scoped multiview fill input, without synthesis."""
import argparse,hashlib,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path[:0]=[str(ROOT/'level-editor/refinement'),str(Path(__file__).parent)]
from render_slots import acquire,release

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--pool',required=True);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);base=ROOT/'level-editor/work/active/croisement02';root=base/'cart-motion-completion-oct13-v1/north-cart';src=root/'box-geometry-candidate-v1';receipt=base/'approval-receipts/seven-scoped-oct20-v2.json';assert sha(receipt)=='0db9c43cb25f953ae47db7bc86c5146b16eb86b1aea3560f6bae8ef3ca8fbf54';m=json.loads((src/'manifest.json').read_text());assert m['model_sha256']=='e135dd15d2206f8e50c95d3c91045b1bee6667741cf6f8008a292ce113e71b57';assert sha(src/'candidate.glb')==m['model_sha256'];saved=json.loads((src/'saved-review.json').read_text());assert sha(src/'candidate.blend')==saved['editable_sha256'];dest=root/'box-texture-input-v1';dest.mkdir(exist_ok=False);acquire(directory=args.pool)
 try:
  import bpy,numpy as np
  from PIL import Image,ImageDraw
  from mathutils import Vector
  from log_trap_state_candidate import material
  bpy.ops.wm.open_mainfile(filepath=str(src/'candidate.blend'));scene=bpy.context.scene;objects=[o for o in scene.objects if o.type=='MESH'];box=next(o for o in objects if o.name=='Detached finite box');signature=lambda:hashlib.sha256(json.dumps([(o.name,[list(v.co)for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons],list(map(list,o.matrix_world)))for o in sorted(objects,key=lambda o:o.name)],separators=(',',':')).encode()).hexdigest();before=signature();contract=json.loads((ROOT/'level-editor/library/mission-states/croisement02/contracts/Emb09_FoB_JMS-north-cart.json').read_text());e=next(e for e in contract['native']['elements']if e['id']=='target17');f=e['frames'][99];source=ROOT/'level-editor/library'/f['path'];assert sha(source)==f['sha256'];rgba=np.array(Image.open(source).convert('RGBA'));origin=np.array(e['display_position'])+f['offset'];anchor=np.array(m['position']);sin,cos=math.sin(math.radians(35)),math.cos(math.radians(35));ray=Vector((0,-cos,sin));mask=Image.new('L',(f['width'],f['height']));draw=ImageDraw.Draw(mask);visible=[];box['projection_min_cosine']=.15
  def mapxy(local):
   p=box.matrix_world@local;return np.array([p.x+anchor[0],(-p.y+anchor[2])*sin-(p.z+anchor[1])*cos])
  for face in box.data.polygons:
   normal=box.matrix_world.to_3x3().inverted().transposed()@face.normal;normal.normalize();eligible=normal.dot(ray)>.15;visible.append(eligible)
   if eligible:draw.polygon([tuple(mapxy(box.data.vertices[i].co)-origin)for i in face.vertices],fill=255)
  accepted=(np.array(mask)>0)&(rgba[:,:,3]>0);domain=rgba.copy();domain[~accepted,3]=0;Image.fromarray(domain).save(dest/'source-domain.png');assert np.array_equal(domain[accepted,:3],rgba[accepted,:3]);paint=material(dest/'source-domain.png');paint.name='Exact north box native source projection';gray=bpy.data.materials.new('Unknown box surfaces');gray.use_nodes=True;gray.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(.17,.17,.17,1);box.data.materials.clear();box.data.materials.append(paint);box.data.materials.append(gray);uv=box.data.uv_layers.new(name='Native target projection')
  for face,known in zip(box.data.polygons,visible):
   face.material_index=0 if known else 1
   for loop in face.loop_indices:
    point=mapxy(box.data.vertices[box.data.loops[loop].vertex_index].co)-origin;uv.data[loop].uv=(point[0]/f['width'],1-point[1]/f['height'])
  assert signature()==before
  refs=[];track=json.loads((root/'box-source-track-v1/observations.json').read_text())['rows']
  for frame in [82,87,94,99]:
   row=next(r for r in track if r['frame']==frame);ff=e['frames'][frame];pp=ROOT/'level-editor/library'/ff['path'];assert sha(pp)==ff['sha256'];oo=np.array(e['display_position'])+ff['offset'];bounds=np.array(row['bounds'])+[-4,-4,4,4];crop=Image.open(pp).convert('RGBA').crop(tuple(bounds-np.tile(oo,2)));bg=Image.new('RGBA',crop.size,'#122337');bg.alpha_composite(crop);bg.resize((crop.width*4,crop.height*4),Image.Resampling.NEAREST).save(dest/f'reference-{frame}.png');refs.append(dict(frame=frame,path=f'reference-{frame}.png',source_sha256=ff['sha256'],limits='Same object native wood; ground shadow/context is reference only, not geometry or transferable protected material.'))
  for o in objects:o.hide_render=o!=box
  scene.render.resolution_x=scene.render.resolution_y=256;points=[box.matrix_world@Vector(p)for p in box.bound_box];lo=Vector(tuple(min(p[i]for p in points)for i in range(3)));hi=Vector(tuple(max(p[i]for p in points)for i in range(3)));center=(lo+hi)/2;scene.camera.data.ortho_scale=(hi-lo).length*1.25;scene.render.film_transparent=True;sheet=Image.new('RGB',(1024,512),'#122337');solid=Image.new('RGB',(1024,512),'#122337')
  for i in range(8):
   angle=i*math.tau/8;direction=Vector((math.sin(angle)*cos,-math.cos(angle)*cos,sin));scene.camera.location=center+direction*1000;scene.camera.rotation_euler=(center-scene.camera.location).to_track_quat('-Z','Y').to_euler()
   for kind,out in [('actual',sheet),('solid',solid)]:
    scene.view_layers[0].material_override=gray if kind=='solid'else None;scene.render.filepath=str(dest/f'{kind}-{i}.png');bpy.ops.render.render(write_still=True);im=Image.open(scene.render.filepath);out.paste(im,((i%4)*256,(i//4)*256),im)
  sheet.save(dest/'input.png');solid.save(dest/'solid.png');scene.view_layers[0].material_override=None;assert signature()==before;bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(dest/'input-model.blend'),compress=True);bpy.ops.wm.open_mainfile(filepath=str(dest/'input-model.blend'));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'];assert signature()==before
  report=dict(status='SOURCE PROJECTION AND FILL INPUT PREPARATION; input approval pending',approved_geometry_sha256=m['model_sha256'],approval_receipt_sha256=sha(receipt),editable_sha256=sha(dest/'input-model.blend'),geometry_signature_before=before,geometry_signature_after=signature(),source_sha256=f['sha256'],source_domain_sha256=sha(dest/'source-domain.png'),source_accepted_pixels=int(accepted.sum()),source_facing_faces=sum(visible),unknown_faces=len(visible)-sum(visible),known_rgb_exact=True,projection_min_cosine=.15,references=refs,dimensions=[1024,512],limits=['Only Detached finite box material preparation. All geometry/transforms preserved; other20 parts untouched.','Source mask accepts native alpha only inside approved source-facing physical polygons; adjacent ground shadow excluded.','Narrow grazing side and hidden faces remain gray. Dark visible wood remains native, not editable merely because dark.','No generation call. Future fill must protect native pixels locally; provider mask support is not assumed.','Geometry approved; synthesis input, generated appearance and physical motion separately pending.']);(dest/'scope.json').write_text(json.dumps(report,indent=2)+'\n');print(report,flush=True)
 finally:release()
if __name__=='__main__':main()

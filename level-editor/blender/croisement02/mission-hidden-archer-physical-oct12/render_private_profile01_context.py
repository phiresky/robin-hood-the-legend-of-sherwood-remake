"""Saved geometry/appearance views for four private profile01 phases and Tree00 contact."""
from pathlib import Path
import json,hashlib,math,bpy
from mathutils import Vector,Matrix
ROOT=Path(__file__).resolve().parents[4];BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';EXPORT=BASE/'private-phase-exports-v1/exports-v1';OUT=BASE/'saved-four-phase-review-v1';OUT.mkdir(exist_ok=False)
q=json.loads((BASE/'qualification.json').read_text());tree=next(x for x in q['rows'][0]['bounds_candidates']if x['id']=='croisement02-tree-00');treepath=BASE/'downstream'/'level-editor/library'/tree['model'];sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert sha(treepath)==tree['model_sha256'];exports=json.loads((EXPORT/'summary.json').read_text())['phases'];s,c=math.sin(math.radians(35)),math.cos(math.radians(35));right=Vector((1,0,0));up=Vector((0,s,c));ray=Vector((0,-c,s));rows=[]
def setup():
 scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_percentage=100;scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.6;scene.view_settings.view_transform='Standard';scene.view_settings.look='None';bpy.ops.object.camera_add();cam=bpy.context.object;cam.data.type='ORTHO';cam.data.clip_end=2000;scene.camera=cam;return scene,cam
def render(scene,cam,phase,mode,index,width,depth):
 center=Vector((159,-s*144-c*depth,-c*144+s*depth));turn=Matrix.Rotation(math.radians(index*45),3,'Z');direction=turn@ray;cam.location=center+direction*300;cam.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();cam.data.ortho_scale=width;scene.render.resolution_x=512;scene.render.resolution_y=512;scene.render.filepath=str(OUT/f'{phase}-{mode}-{index}.png');bpy.ops.render.render(write_still=True);rows.append(dict(phase=phase,mode=mode,view=index,path=scene.render.filepath))
for record in exports:
 phase=record['phase'];model=Path(record['output']['path']);assert sha(model)==record['output']['sha256']
 for mode in ['textured','solid','context']:
  bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False);bpy.ops.import_scene.gltf(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'];depths=[(o.matrix_world@v.co).dot(ray)for o in objects for v in o.data.vertices];depth=(min(depths)+max(depths))/2
  if mode=='context':
   before=set(bpy.context.scene.objects);bpy.ops.import_scene.gltf(filepath=str(treepath));new=set(bpy.context.scene.objects)-before;t=tree['placement']['transform'];assert t['rot_deg']==0
   for o in new:
    if o.parent not in new:o.location+=Vector((t['dx'],-t['dy']/s,t['dz']))
  elif mode=='solid':
   mat=bpy.data.materials.new('Opaque neutral private geometry');mat.use_nodes=True;bsdf=mat.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.44,.5,.36,1);bsdf.inputs['Roughness'].default_value=1
   for o in objects:
    for slot in o.material_slots:slot.material=mat
  scene,cam=setup()
  if mode=='textured':scene.world.node_tree.nodes['Background'].inputs[1].default_value=0
  for i in ([0,1] if mode=='context' else range(8)):render(scene,cam,phase,mode,i,180 if mode=='context' else 130,depth)
(OUT/'manifest.json').write_text(json.dumps(dict(status='PRIVATE_GEOMETRY_AND_CONTACT_REVIEW_PENDING',rows=rows,tree_sha256=sha(treepath),limits=['All four exported poses are unapproved private candidates.','Gray inferred backs have no final texture fill.','Context is current static Tree00 geometry, not source-role ordered native loop composition.','Original camera is view0 in every mode; solid/textured ordering matches.']),indent=2)+'\n')

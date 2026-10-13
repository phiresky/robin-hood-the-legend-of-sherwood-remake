"""Prepare explicitly masked rear-only texture inputs from approved geometry."""
from pathlib import Path
import hashlib, json, math
import bpy
import numpy as np
from PIL import Image
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from scipy.ndimage import binary_dilation

ROOT=Path(__file__).resolve().parents[4]
BASE=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1/contact-candidate-v5'
OUT=BASE/'unknown-texture-input-v1'
OUT.mkdir(exist_ok=False)
WORKER=OUT/'worker';VIEWS=WORKER/'modified/views';VIEWS.mkdir(parents=True)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
approval=BASE/'geometry-card-v1/user-approval-next36.json'
user=json.loads(approval.read_text());assert user['status']=='USER_APPROVED_ALL_14_SCOPED_CARDS'
assert any(row['id']=='croisement02-tree00-archer01-bounded-foliage-geometry'for row in user['cards'])
construction=json.loads((BASE/'temporal-v1/report.json').read_text());model=BASE/'temporal-v1/frame-00.glb'
assert sha(model)==construction['frames'][0]['model']['sha256']
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(model))
scene=bpy.context.scene
objects=[o for o in scene.objects if o.type=='MESH' and o.name.startswith(('Reconstructed left contact','Reconstructed right contact'))]
assert len(objects)==4
for o in scene.objects:
 if o.type=='MESH':o.hide_render=o not in objects
for o in objects:
 if o.data.shape_keys:
  o.data.shape_keys.animation_data_clear()
  for key in o.data.shape_keys.key_blocks[1:]:key.value=0
collection=bpy.data.collections.new('croisement02-tree00-local-rear-texture');scene.collection.children.link(collection)
for o in objects:
 collection.objects.link(o);o['asset_group']='croisement02-tree00-local-rear-texture';o['source_node']='croisement02-tree00-local-rear-texture'
unknown_slots={o.name:{i for i,slot in enumerate(o.material_slots) if 'rear' in slot.material.name.lower()}for o in objects}
assert all(unknown_slots.values())
receivers={o.name:[p.index for p in o.data.polygons if p.material_index in unknown_slots[o.name]]for o in objects}
(OUT/'material-slot-identity.json').write_text(json.dumps({o.name:{'slots':[slot.material.name for slot in o.material_slots],'unknown_slots':sorted(unknown_slots[o.name]),'unknown_faces':len(receivers[o.name])}for o in objects},indent=2)+'\n')
assert all(receivers.values())
# Keep the editable source with original materials and all retained context intact.
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(WORKER/'model.blend'),compress=True)
vertices=[];triangles=[];observed=[]
for o in objects:
 o.data.calc_loop_triangles();offset=len(vertices)
 vertices.extend(o.matrix_world@v.co for v in o.data.vertices)
 for tri in o.data.loop_triangles:
  triangles.append(tuple(offset+v for v in tri.vertices));observed.append(tri.material_index not in unknown_slots[o.name])
tree=BVHTree.FromPolygons(vertices,triangles,all_triangles=True)
original_slots={o.name:[slot.material for slot in o.material_slots]for o in objects}
conditioning={}
for o in objects:
 for slot_index in unknown_slots[o.name]:
  mat=o.material_slots[slot_index].material.copy();mat.name+=' / gray conditioning with original alpha'
  for node in mat.node_tree.nodes:
   if node.type=='BSDF_PRINCIPLED':
    for name in ['Base Color','Emission Color']:
     socket=node.inputs.get(name)
     if socket:
      for link in list(socket.links):mat.node_tree.links.remove(link)
      socket.default_value=(.42,.42,.42,1)
    if node.inputs.get('Emission Strength'):node.inputs['Emission Strength'].default_value=0
    node.inputs['Roughness'].default_value=1
  conditioning[(o.name,slot_index)]=mat

gray=bpy.data.materials.new('Unapproved rear: neutral gray conditioning');gray.use_nodes=True
bsdf=gray.node_tree.nodes.get('Principled BSDF');bsdf.inputs['Base Color'].default_value=(.42,.42,.42,1);bsdf.inputs['Roughness'].default_value=1
scene.render.engine='CYCLES';scene.cycles.samples=16;scene.cycles.transparent_max_bounces=128;scene.render.threads_mode='FIXED';scene.render.threads=2
scene.render.film_transparent=True;scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGBA';scene.render.resolution_x=scene.render.resolution_y=512;scene.render.resolution_percentage=100
scene.world.use_nodes=True;scene.world.node_tree.nodes['Background'].inputs[0].default_value=(1,1,1,1);scene.world.node_tree.nodes['Background'].inputs[1].default_value=.55
scene.view_settings.view_transform='Standard';scene.view_settings.look='None'
bpy.ops.object.camera_add();camera=bpy.context.object;scene.camera=camera;camera.data.type='ORTHO';camera.data.ortho_scale=52;camera.data.clip_end=1500
s,c=math.sin(math.radians(35)),math.cos(math.radians(35));center=Vector((189,-s*125-c*552,-c*125+s*552));right=Vector((1,0,0));up=Vector((0,s,c));ray=Vector((0,-c,s))
sheets={kind:Image.new('RGB',(2048,1024),(24,66,95))for kind in ['textured','solid']};records=[];proof=[]
for index in range(8):
 turn=Matrix.Rotation(index*math.pi/4,3,'Z');direction=turn@ray;camera.location=center+direction*200;camera.rotation_euler=Matrix((turn@right,turn@up,direction)).transposed().to_euler();bpy.context.view_layer.update();matrix=camera.matrix_world.copy()
 occupied=np.zeros((512,512),bool);known=np.zeros((512,512),bool)
 for y in range(512):
  for x in range(512):
   origin=matrix.translation+matrix.col[0].to_3d()*((x+.5-256)*52/512)+matrix.col[1].to_3d()*((256-y-.5)*52/512)
   hit,normal,face,distance=tree.ray_cast(origin,-matrix.col[2].to_3d())
   if hit is not None:occupied[y,x]=True;known[y,x]=observed[face]
 protected=binary_dilation(known,iterations=1);editable=occupied&~protected
 for mode in ['textured','solid']:
  for o in objects:
   for slot_index,slot in enumerate(o.material_slots):slot.material=gray if mode=='solid' else conditioning.get((o.name,slot_index),original_slots[o.name][slot_index])
  raw=VIEWS/f'view-{index}-{mode}-transparent.png';scene.render.filepath=str(raw);bpy.ops.render.render(write_still=True)
  rgba=Image.open(raw).convert('RGBA');background=Image.new('RGBA',rgba.size,(24,66,95,255));background.alpha_composite(rgba)
  background.convert('RGB').save(VIEWS/f'view-{index}-{mode}.png');sheets[mode].paste(background.convert('RGB'),((index%4)*512,(index//4)*512))
  if mode=='textured':
   actual=np.array(rgba)[:,:,3]>0;editable&=actual
 Image.fromarray(occupied.astype(np.uint8)*255).save(VIEWS/f'view-{index}-object-mask.png')
 Image.fromarray(editable.astype(np.uint8)*255).save(VIEWS/f'view-{index}-edit-mask.png')
 ownership=np.full((512,512,4),255,np.uint8);ownership[editable,:3]=0;Image.fromarray(ownership).save(VIEWS/f'view-{index}-known.png')
 records.append(dict(index=index,azimuth_degrees=index*45,camera_matrix_world=[list(row)for row in matrix],camera_location=list(camera.location),camera_rotation_euler=list(camera.rotation_euler),ortho_scale=52,crop=dict(left=0,top=0,width=512,height=512),ownership_sha256=sha(VIEWS/f'view-{index}-known.png')))
 proof.append(dict(view=index,occupied=int(occupied.sum()),protected=int(protected.sum()),editable=int(editable.sum()),known_visible_rule='Conservative geometry first hits on exact native owner front and independent background receiver front; one-pixel dilation. Alpha holes on known fronts remain protected conservatively.'))
 print(index,proof[-1]['editable'],flush=True)
for kind,sheet in sheets.items():sheet.save(WORKER/'modified'/f'{kind}.png')
for o in objects:
 for slot,material in zip(o.material_slots,original_slots[o.name]):slot.material=material
manifest=dict(version=1,asset_id='croisement02-tree00-local-rear-texture',scene_name=scene.name,collection_name=collection.name,tile_size=[512,512],layout=dict(columns=4,rows=2),elevation_degrees=35,source_image=str(BASE.parent/'source-body-review-input-v1/known-source.png'),source_sha256=sha(BASE.parent/'source-body-review-input-v1/known-source.png'),source_blend=str(WORKER/'model.blend'),source_mask_evidence={str(approval):sha(approval),str(model):sha(model)},object_names=[o.name for o in objects],render_object_names=[o.name for o in objects],texture_receiver_object_names=[o.name for o in objects],texture_receiver_face_indices=receivers,views=records,texture_material_suffix='local-rear-only-v1',projection_layers=[],known_rule='Only explicitly identified inferred rear material faces on the four reconstructed bodies may receive generated RGB. Sourcefronts, receiverfronts, all retained parent meshes, original alpha and all poses remain protected.',limitations=['New texture input scope requires grouped user approval.','Only RGB on four rear surfaces; preserve existing alpha, geometry, morphs, source-front UVs/materials.','Rear geometry is shared across14poses but owner UVs differ; transfer RGB separately into each pose while retaining its exact original alpha and source-front materials.','Blue background is excluded by explicit object/edit masks; never part of the asset.'])
(WORKER/'modified/views.json').write_text(json.dumps(manifest,indent=2)+'\n')
(OUT/'preparation.json').write_text(json.dumps(dict(status='PREPARED_PENDING_INPUT_SCOPE_REVIEW_NO_API',approved_geometry_sha256=sha(model),user_approval_sha256=sha(approval),blend_sha256=sha(WORKER/'model.blend'),views=proof,known_source_and_background_fronts_protected=True,background_rgb=[24,66,95],limitations=manifest['limitations']),indent=2)+'\n')

"""Derive crown-only editable views while protecting existing wood appearance."""
from pathlib import Path
import sys, json, hashlib, math, os
import bpy, numpy as np
from mathutils import Vector
from PIL import Image
W=Path.cwd(); P=Path(__file__).resolve().parent
B=P.parent/'five-tree-root-input-oct19-v1'; R=P.parent/'tree23-root-input-oct19-v1/producer-reference'
sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender'),str(R/'level-editor/blender/leicester')]
n=int(sys.argv[sys.argv.index('--')+1]);scope='crown'
from refinement_review import _tree
from experiment_multiview_texture import _solid_views
from foliage_trees import geometry_hash
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
case=json.loads((P/'approved-cases.json').read_text())[str(n)]
H=B/'level-editor/work/active/croisement02/restart3-review-batches/pending-next30-next34-hub-v1'
approval=H/'user-approval-v1.json'; decision=json.loads(approval.read_text())
assert sha(H/'scope-manifest.json')==decision['manifest_sha256']==case['approval_manifest_sha256']
assert any(c['id']==case['card_id'] and c['scope']==case['approved_scope'] for c in decision['approved_cards'])
for row in json.loads((B/'transfer.json').read_text()):assert sha(B/row['path'])==row['sha256']
for row in json.loads((R/'transfer.json').read_text())['files']:assert sha(R/row['relative'])==row['sha256']
card={'asset_id':f'croisement01-tree-{n:02d}'}
model=B/case['model'];expected=case['model_sha256'];assert sha(model)==expected
O=P/f'tree{n:02d}'/scope;assert not O.exists()
cfg=json.loads((R/'level-editor/work/active/croisement01/restart2/tree04-v7/assets/croisement01-tree-04/workspace.json').read_text())
try:
 assert sha(model)==expected; O.mkdir(parents=True); (O/'modified/views').mkdir(parents=True)
 os.link(model,O/'model.blend'); bpy.ops.wm.open_mainfile(filepath=str(model)); s=bpy.context.scene
 objects=[o for o in s.objects if o.type=='MESH' and not o.hide_render]
 crown=next(o for o in objects if o.get('source_node')==f'foliage-tree{n:02d}-inferred-crown')
 wood=[o for o in objects if o!=crown]; assert wood; receiver=crown
 fingerprints={o.name:geometry_hash(o)for o in objects}
 col=bpy.data.collections.new(card['asset_id']+' approved '+scope+' fill'); s.collection.children.link(col)
 for o in objects: col.objects.link(o)
 bpy.context.preferences.filepaths.save_version=0; bpy.ops.wm.save_as_mainfile(filepath=str(O/'transport-model.blend'),compress=True)
 s.render.resolution_x=s.render.resolution_y=512; s.render.resolution_percentage=100; s.render.threads_mode='FIXED';s.render.threads=2
 tree,owners,points=_tree(objects);v=np.array(points);center=Vector((v.min(0)+v.max(0))/2);scale=float(np.ptp(v,axis=0).max()*1.12);cameras=[]
 for i in range(8):
  cam=s.camera.copy();cam.data=s.camera.data.copy();s.collection.objects.link(cam);cam.name=f'Crown fill approved angle {i}';cam.data.type='ORTHO';cam.data.ortho_scale=scale;cam.data.clip_end=20000;a=i*math.pi/4;d=Vector((math.sin(a)*math.cos(math.radians(35)),-math.cos(a)*math.cos(math.radians(35)),math.sin(math.radians(35))));cam.location=center+d*1600;cam.rotation_euler=(-d).to_track_quat('-Z','Y').to_euler();cameras.append(cam)
 bpy.context.view_layer.update(); _solid_views(s,cameras,objects,O/'modified/views',lighting=cfg['lighting'])
 views=[];s.render.film_transparent=True; source=R/'level-editor/work/active/croisement01/baseline/covered.png'
 for i,cam in enumerate(cameras):
  s.camera=cam;s.render.filepath=str(O/'modified/views'/f'view-{i}-approved-appearance.png');bpy.ops.render.render(write_still=True)
  actual=np.array(Image.open(s.render.filepath).convert('RGBA'));solid=np.array(Image.open(O/'modified/views'/f'view-{i}-solid.png').convert('RGBA'));editable=np.zeros((512,512),bool)
  frame=cam.data.view_frame(scene=s);left,right=min(p.x for p in frame),max(p.x for p in frame);bottom,top=min(p.y for p in frame),max(p.y for p in frame);direction=cam.matrix_world.to_3x3()@Vector((0,0,-1))
  for y in range(512):
   for x in range(512):
    origin=cam.matrix_world@Vector((left+(x+.5)*(right-left)/512,bottom+(y+.5)*(top-bottom)/512,0));hit,normal,idx,dist=tree.ray_cast(origin,direction)
    if hit is not None and owners[idx]==receiver:editable[511-y,x]=True
  result=actual.copy();result[editable]=solid[editable];result[solid[:,:,3]==0]=[0,0,0,255]
  known=np.zeros((512,512,4),np.uint8);known[:,:,:3]=np.where((~editable)[:,:,None],255,0);known[:,:,3]=255
  Image.fromarray(result).save(O/'modified/views'/f'view-{i}-textured.png');Image.fromarray(known).save(O/'modified/views'/f'view-{i}-known.png')
  views.append({'index':i,'azimuth_degrees':i*45,'camera_matrix_world':[list(r)for r in cam.matrix_world],'camera_location':list(cam.location),'camera_rotation_euler':list(cam.rotation_euler),'ortho_scale':scale,'counts':{'unknown_'+scope:int(editable.sum()),'protected_existing_wood_or_background':int((~editable).sum())},'ownership_sha256':sha(O/'modified/views'/f'view-{i}-known.png')})
 for kind in ('solid','textured'):
  sheet=Image.new('RGBA',(2048,1024))
  for i in range(8):sheet.paste(Image.open(O/'modified/views'/f'view-{i}-{kind}.png'),(i%4*512,i//4*512))
  sheet.save(O/'modified'/f'{kind}.png')
 layers=[{'projection_label':'exterior','source_path':str(source),'source_sha256':sha(source),'receiver_nodes':[o['source_node']for o in objects],'occluder_nodes':[o['source_node']for o in objects]}]
 frames={'version':1,'asset_id':card['asset_id'],'scene_name':s.name,'collection_name':col.name,'tile_size':[512,512],'layout':{'columns':4,'rows':2},'elevation_degrees':35,'views':views,'source_image':str(source),'source_sha256':sha(source),'source_blend':str(O/'transport-model.blend'),'object_names':[o.name for o in objects],'texture_receiver_object_names':[receiver.name],'texture_two_sided_object_names':[crown.name] if scope=='crown'else [],'projection_layers':layers,'lighting':cfg['lighting'],'known_rule':'Only inferred crown color is editable. All existing wood, its qualified source pixels, background and crown transparent gaps are protected. No ground or ownership transfer.','context_crop':{'left':0,'top':0,'right':1408,'bottom':960}}
 (O/'modified/views.json').write_text(json.dumps(frames,indent=2)+'\n')
 assert fingerprints=={o.name:geometry_hash(o)for o in objects};assert sha(model)==expected
 proof={'status':'APPROVED_GEOMETRY_INPUT_PENDING_REVIEW','model_sha256':expected,'transport_model_sha256':sha(O/'transport-model.blend'),'approval':str(approval),'approval_sha256':sha(approval),'geometry_fingerprints':fingerprints,'scope':'Inferred crown color only. Every wood object protected. Geometry, UVs, source pixels and physical alpha unchanged.','views_sha256':sha(O/'modified/views.json'),'known_receiver_pixels':0}
 (O/'derivation-proof.json').write_text(json.dumps(proof,indent=2)+'\n'); (O/'workspace.json').write_text(json.dumps({'asset_id':card['asset_id'],'scene_name':s.name,'collection_name':col.name,'source_path':str(source),'lighting':cfg['lighting']},indent=2)+'\n')
 print('TREE23_INPUT_READY',scope,flush=True)
finally:
 assert sha(model)==expected

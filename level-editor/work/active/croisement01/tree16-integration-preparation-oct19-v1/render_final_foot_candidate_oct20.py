"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=P/'inferred-foot-contour-filter-repair-oct20-v1/model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)==json.loads((P/'inferred-foot-contour-filter-repair-oct20-v1/report.json').read_text())['model_sha256']
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])
# Current ground is a hash-bound identity-node quad at scene Z=0.
import struct
C=B/'ownership-context';T=C/'level-editor/library/3d-assets/croisement01/croisement01-terrain/model.glb'
for row in json.loads((C/'transfer.json').read_text())['files']:assert sha(C/row['relative'])==row['sha256']
raw=T.read_bytes();ln=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+ln]);assert g['nodes']==[{'name':'ground','mesh':0}]
binary=raw[28+ln:];positions=[struct.unpack_from('<fff',binary,i*20)for i in range(4)];assert all(v[2]==0 for v in positions)
xmin,xmax=min(v[0]for v in positions),max(v[0]for v in positions);ymin,ymax=min(v[1]for v in positions),max(v[1]for v in positions)
wood=next(o for o in objects if o['source_node']=='scenery-tree16-wood');points=[wood.matrix_world@v.co for v in wood.data.vertices]

D=P/'native-foot-repaired-composite-oct20-v2';D.mkdir(exist_ok=False);report={'source_model_sha256':sha(model),'terrain_sha256':sha(T),'geometry_changed':False,'terrain_changed':False}
# Reproduce exact canonical terrain vertices, UVs and embedded image without glTF axis reinterpretation.
primitive=g['meshes'][0]['primitives'][0];ia=g['accessors'][primitive['indices']];ib=g['bufferViews'][ia['bufferView']];index_buffer=(T.parent/g['buffers'][ib['buffer']]['uri']).resolve().read_bytes();indices=struct.unpack_from('<'+'H'*ia['count'],index_buffer,ib.get('byteOffset',0)+ia.get('byteOffset',0));assert set(indices)=={0,1,2,3};faces=[indices[i:i+3]for i in range(0,len(indices),3)];report['terrain_indices']=list(indices);report['terrain_index_buffer_sha256']=hashlib.sha256(index_buffer).hexdigest();report['uv_conversion']='glTF upper-left to Blender lower-left: (u,1-v)';(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');mesh=bpy.data.meshes.new('Current terrain diagnostic');mesh.from_pydata(positions,[],faces);mesh.update();ground=bpy.data.objects.new('Current terrain diagnostic',mesh);bpy.context.scene.collection.objects.link(ground)
uv=mesh.uv_layers.new(name='UVMap')
for f in mesh.polygons:
 for li in f.loop_indices:
  u,v=struct.unpack_from('<ff',binary,mesh.loops[li].vertex_index*20+12);uv.data[li].uv=(u,1-v)
imrow=g['images'][0];bv=g['bufferViews'][imrow['bufferView']];data=binary[bv.get('byteOffset',0):bv.get('byteOffset',0)+bv['byteLength']];ip=D/'current-ground.jpg';ip.write_bytes(data)
mat=bpy.data.materials.new('Current terrain exact embedded texture');mat.use_nodes=True;nodes=mat.node_tree.nodes;nodes.clear();out=nodes.new('ShaderNodeOutputMaterial');em=nodes.new('ShaderNodeEmission');tex=nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(ip));mat.node_tree.links.new(tex.outputs['Color'],em.inputs[0]);mat.node_tree.links.new(em.outputs[0],out.inputs[0]);mesh.materials.append(mat)
from mathutils import Vector
import math
scene=bpy.context.scene;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.resolution_percentage=100;scene.render.film_transparent=False
sine,cosine=math.sin(math.radians(35)),math.cos(math.radians(35));direction=Vector((0,-cosine,sine));down=Vector((0,-sine,-cosine))
def render(name,crop,resolution):
 l,t,r,b=crop;assert r-l==b-t
 center=Vector(((l+r)/2,0,0))+down*((t+b)/2)
 scene.camera.location=center+direction*10000;scene.camera.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler();scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=r-l;scene.camera.data.clip_end=100000
 scene.render.resolution_x=scene.render.resolution_y=resolution;scene.render.filepath=str(D/(name+'.png'));bpy.ops.render.render(write_still=True)
 return {'name':name,'native_crop':crop,'resolution':resolution,'camera_matrix':list(map(list,scene.camera.matrix_world))}
report['renders']=[render('native-composite',[840,230,1096,486],256),render('native-foot-detail',[909,345,989,425],512)]
for o in objects:o.hide_render=True
report['renders'].append(render('native-ground-only',[840,230,1096,486],256))
for o in objects:o.hide_render=False
context=bpy.data.images['context.png'];assert list(context.size)==[145,443] and context.packed_file
(D/'original-context.png').write_bytes(bytes(context.packed_file.data));report['original_context_native_crop']=[897,0,1042,443]
report['original_context_sha256']=sha(D/'original-context.png');report['status']='NATIVE_COMPOSITE_PENDING_VISUAL_REVIEW';(D/'report.json').write_text(json.dumps(report,indent=2)+'\n');assert sha(model)==report['source_model_sha256'];print(json.dumps(report))
# Complete saved-model views use exact approved camera matrices; ground hidden for isolation.
manifest=B/rel.replace('/combined-candidate-v2','/crown/experiment/views.json')
frames=json.loads(manifest.read_text());assert len(frames['views'])==8
from mathutils import Matrix
ground.hide_render=True;scene.render.resolution_x=scene.render.resolution_y=512;scene.render.film_transparent=True
for frame in frames['views']:
 scene.camera.matrix_world=Matrix(frame['camera_matrix_world']);scene.camera.data.ortho_scale=frame['ortho_scale'];scene.render.filepath=str(D/('view-'+str(frame['index'])+'.png'));bpy.ops.render.render(write_still=True)
print('EIGHT_SAVED_MODEL_VIEWS_COMPLETE')

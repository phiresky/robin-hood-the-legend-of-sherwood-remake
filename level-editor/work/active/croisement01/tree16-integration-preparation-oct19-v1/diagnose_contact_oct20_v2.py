"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=B/rel/'model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='d871227729c59c978bcf121c1a07852c46ddfc52875bff3aaeb92af752d12bab'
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
parent=list(range(len(points)))
def find(i):
 while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 return i
for e in wood.data.edges:
 a,b=e.vertices;parent[find(a)]=find(b)
groups={}
for i,v in enumerate(points):groups.setdefault(find(i),[]).append(v)
contacts=[]
for vs in groups.values():
 lo=min(v.z for v in vs);feet=[v for v in vs if v.z<=lo+0.02];inside=all(xmin<=v.x<=xmax and ymin<=v.y<=ymax for v in feet)
 contacts.append({'vertices':len(vs),'minimum_z':lo,'near_minimum_vertices':len(feet),'near_minimum_max_gap':max(abs(v.z)for v in feet),'feet_inside_current_ground':inside,'meets_current_plane':abs(lo)<0.02 and inside})
contact={'status':'PASS' if all(c['meets_current_plane']for c in contacts) else 'HOLD','terrain_sha256':sha(T),'tree_model_sha256':sha(model),'wood_components':contacts,'claim':'Connected wood components each have a foot within0.02 of exact current ground; not a full neighborhood occlusion proof.'}
(P/'current-ground-contact.json').write_text(json.dumps(contact,indent=2)+'\n')

D=P/'contact-diagnostic-oct20-v2';D.mkdir(exist_ok=False)
wood.data.calc_loop_triangles();crossings=[];below=[]
for tri in wood.data.loop_triangles:
 vs=[points[i]for i in tri.vertices]
 if min(v.z for v in vs)<0<max(v.z for v in vs):
  intersections=[]
  for a,b in zip(vs,vs[1:]+vs[:1]):
   if a.z*b.z<0:intersections.append(a+(b-a)*(-a.z/(b.z-a.z)))
  if len(intersections)==2:crossings.append([list(v)for v in intersections])
 if max(v.z for v in vs)<0:below.append(tri.index)
report={'status':'DIAGNOSTIC_NOT_COMPLETION','model_sha256':sha(model),'terrain_sha256':sha(T),'minimum_z':min(v.z for v in points),'maximum_z':max(v.z for v in points),'vertices_below_ground':sum(v.z<0 for v in points),'plane_crossing_triangles':len(crossings),'wholly_buried_triangles':len(below),'intersection_segments':crossings,'geometry_changed':False,'interpretation':'Prior min-Z test rejects penetration as well as floating. Actual triangle intersection and native contact views needed to distinguish.'}
(D/'report.json').write_text(json.dumps(report,indent=2)+'\n')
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
foot=[v for v in points if v.z<8];center=sum(foot,Vector())/len(foot);center.z=14
scene=bpy.context.scene;scene.render.resolution_x=scene.render.resolution_y=768;scene.render.resolution_percentage=100;scene.render.threads_mode='FIXED';scene.render.threads=2;scene.render.film_transparent=False
for name,az in [('native',0),('rear',180),('side',90)]:
 d=Vector((math.sin(math.radians(az))*math.cos(math.radians(35)),-math.cos(math.radians(az))*math.cos(math.radians(35)),math.sin(math.radians(35))))
 scene.camera.location=center+d*1600;scene.camera.rotation_euler=(-d).to_track_quat('-Z','Y').to_euler();scene.camera.data.type='ORTHO';scene.camera.data.ortho_scale=120;scene.camera.data.clip_end=10000;scene.render.filepath=str(D/(name+'.png'));bpy.ops.render.render(write_still=True)
assert sha(model)==report['model_sha256'];print(json.dumps({k:v for k,v in report.items()if k!='intersection_segments'}))

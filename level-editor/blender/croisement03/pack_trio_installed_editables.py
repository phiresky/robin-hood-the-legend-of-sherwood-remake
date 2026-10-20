"""Pack exact installed static GLB scenes as final editable preservation copies."""
import sys,json,hashlib,struct
from pathlib import Path
import bpy,numpy as np
from mathutils import Quaternion
from mathutils.kdtree import KDTree
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
source,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();acquire(directory=pool)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def accessor(doc,binary,index):
 a=doc['accessors'][index];assert not a.get('sparse');v=doc['bufferViews'][a['bufferView']];assert v['buffer']==0;types={5126:np.float32,5125:np.uint32,5123:np.uint16,5121:np.uint8};dt=np.dtype(types[a['componentType']]);dim={'VEC3':3,'SCALAR':1}[a['type']];offset=v.get('byteOffset',0)+a.get('byteOffset',0);return np.ndarray((a['count'],dim),dtype=dt,buffer=binary,offset=offset,strides=(v.get('byteStride',dt.itemsize*dim),dt.itemsize)).copy()
def mesh_points():
 allpoints=[];centers=[];triangles=0
 for o in bpy.context.scene.objects:
  if o.type!='MESH':continue
  o.data.calc_loop_triangles()
  for t in o.data.loop_triangles:
   points=np.array([list(o.matrix_world@o.data.vertices[i].co) for i in t.vertices]);allpoints.extend(points);centers.append(points.mean(axis=0));triangles+=1
 return np.asarray(allpoints),np.asarray(centers),triangles

def distance(a,b):
 tree=KDTree(len(b))
 for i,p in enumerate(b):tree.insert(p,i)
 tree.balance();return max(tree.find(p)[2]for p in a)
try:
 out.mkdir();rows=[]
 for identity in ['croisement03-tree-12','croisement03-tree-13','croisement03-tree-14','croisement03-terrain']:
  p=source/'3d-assets/croisement03'/identity/'model.glb';pin=sha(p);raw=p.read_bytes();n=struct.unpack_from('<I',raw,12)[0];d=json.loads(raw[20:20+n]);binary=raw[28+n:];points=[];centers=[];triangles=0;materials=set()
  def visit(i,parent):
   global triangles
   node=d['nodes'][i]
   if 'matrix'in node:m=np.array(node['matrix']).reshape(4,4).T
   else:
    m=np.eye(4);q=node.get('rotation',[0,0,0,1]);rot=np.array(Quaternion((q[3],q[0],q[1],q[2])).to_matrix());m[:3,:3]=rot@np.diag(node.get('scale',[1,1,1]));m[:3,3]=node.get('translation',[0,0,0])
   world=parent@m
   if 'mesh'in node:
    for prim in d['meshes'][node['mesh']]['primitives']:
     assert prim.get('mode',4)==4;v=accessor(d,binary,prim['attributes']['POSITION']);idx=accessor(d,binary,prim['indices']).ravel()if'indices'in prim else np.arange(len(v));assert len(idx)%3==0;v=(np.c_[v,np.ones(len(v))]@world.T)[:,:3];v=v[:,[0,2,1]]*np.array([1,-1,1]);ts=v[idx].reshape(-1,3,3);points.extend(ts.reshape(-1,3));centers.extend(ts.mean(axis=1));triangles+=len(ts);materials.add(prim.get('material'))
   for child in node.get('children',[]):visit(child,world)
  for i in d['scenes'][d.get('scene',0)]['nodes']:visit(i,np.eye(4))
  bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(p.resolve()),merge_vertices=False);bpy.context.view_layer.update();a,c,count=mesh_points();expected=np.asarray(points);expected_centers=np.asarray(centers);assert count==triangles
  error=max(distance(a,expected),distance(expected,a),distance(c,expected_centers),distance(expected_centers,c));assert error<.001,(identity,error)
  expected_images=set()
  def refs(v):
   if isinstance(v,dict):
    for key,value in v.items():
     if key.endswith('Texture') and isinstance(value,dict)and'index'in value:
      image=d['images'][d['textures'][value['index']]['source']];assert'bufferView'in image;view=d['bufferViews'][image['bufferView']];data=binary[view.get('byteOffset',0):view.get('byteOffset',0)+view['byteLength']];expected_images.add(hashlib.sha256(data).hexdigest())
     else:refs(value)
   elif isinstance(v,list):
    for q in v:refs(q)
  for i in materials:
   if i is not None:refs(d['materials'][i])
  bpy.ops.file.pack_all();packed={hashlib.sha256(im.packed_file.data).hexdigest()for im in bpy.data.images if im.packed_file};assert expected_images<=packed,(identity,'missing original image bytes')
  dest=out/(identity+'.blend');bpy.ops.wm.save_as_mainfile(filepath=str(dest.resolve()));bpy.ops.wm.open_mainfile(filepath=str(dest.resolve()),load_ui=False);bpy.context.view_layer.update();after,cc,nn=mesh_points();assert nn==count and np.array_equal(a,after) and np.array_equal(c,cc);assert all(im.packed_file for im in bpy.data.images if im.source=='FILE');assert sha(p)==pin
  rows.append({'asset':identity,'source':str(p),'source_sha256':pin,'editable':str(dest),'editable_sha256':sha(dest),'triangles':count,'maximum_import_world_vertex_or_centroid_error':error,'reopened_geometry_exact':True,'original_material_image_bytes_preserved':len(expected_images),'packed_images':len(packed),'scope':'Installed default scene; original authoring sources/partition recipes retained separately'})
 (out/'reopen-proof.json').write_text(json.dumps({'status':'PASS_INSTALLED_STATIC_SCENE_PACKED_AND_REOPENED','rows':rows,'no_canonical_writes':True,'limits':['Preservation editables import exact published static scenes. Native resource-driven animation retained separately.','No claim that export serialization reproduces identical GLB bytes. Original exact runtime GLBs remain retained.']},indent=2)+'\n');print([(r['asset'],r['triangles'],r['packed_images'])for r in rows])
finally:release()

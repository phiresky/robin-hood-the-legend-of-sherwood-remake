"""Add narrow inferred roof undersides while preserving every roof slope vertex."""
from pathlib import Path
import os,json,hashlib,collections,math
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,bmesh
from mathutils import Vector
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'hidden-eave-inset-oct20-v1';B=L/'foundation-continuation-oct19-v1/candidate.blend'
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert h(B)=='5cbf52769d3d0cfb15a21c8ebd08959ccc4e5a09c1a82ecb5b56a03095c1fa96'
bpy.ops.wm.open_mainfile(filepath=str(B));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();rows=[]
mat=bpy.data.materials.new('Inferred narrow roof underside awaiting projection');mat.diffuse_color=(.32,.32,.32,1);mat.use_nodes=True;mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(.32,.32,.32,1)
for o in bpy.data.collections['york Working'].all_objects:
 if o.type!='MESH' or o.get('source_node')not in {'building-633','building-634','building-648','building-649'}:continue
 old=o.data;verts=[v.co.copy()for v in old.vertices];world=[o.matrix_world@v for v in verts];roof=[];wall=[]
 for p in old.polygons:
  a,b,c=[world[i]for i in list(p.vertices)[:3]];n=(b-a).cross(c-a).normalized()
  (roof if n.z>.15 else wall).append(p)
 assert roof and wall
 edges=collections.Counter();directed={}
 for p in roof:
  vs=list(p.vertices)
  for a,b in zip(vs,vs[1:]+vs[:1]):k=tuple(sorted((a,b)));edges[k]+=1;directed[k]=(a,b)
 boundary=[directed[k]for k,n in edges.items()if n==1];ids=sorted({i for a,b in boundary for i in [a,b]});assert len(ids)>=4
 center=sum((world[i] for i in ids),Vector())/len(ids);mapping={};toward=Vector((0,-math.cos(math.radians(35)),math.sin(math.radians(35))));front=set()
 for face in wall:
  aa,bb,cc=[world[i]for i in list(face.vertices)[:3]]
  if (bb-aa).cross(cc-aa).normalized().dot(toward)>1e-6:front.update(face.vertices)
 for i in ids:
  if i in front:mapping[i]=i;continue
  p=world[i];inset=Vector((center.x-p.x,center.y-p.y,0));assert inset.length>0;inset.normalize();q=p+inset*1.5-Vector((0,0,2.5));mapping[i]=len(verts);verts.append(o.matrix_world.inverted()@q)
 # Roof remains exact; adjoining wall ring moves inward/down and a fascia closes it.
 originals=roof+wall;faces=[list(p.vertices)for p in roof]+[[mapping.get(i,i)for i in p.vertices]for p in wall]+[list(dict.fromkeys([b,a,mapping[a],mapping[b]]))for a,b in boundary if len(set([b,a,mapping[a],mapping[b]]))>=3]
 mesh=bpy.data.meshes.new(old.name+' / narrow eave');mesh.from_pydata(verts,[],faces);mesh.update()
 for m in old.materials:mesh.materials.append(m)
 mesh.materials.append(mat)
 for p in mesh.polygons:p.material_index=len(mesh.materials)-1
 for dst,src in zip(mesh.polygons,originals):dst.material_index=src.material_index;dst.use_smooth=src.use_smooth
 for uv in old.uv_layers:
  target=mesh.uv_layers.new(name=uv.name)
  for dst,src in zip(mesh.polygons,originals):
   for dl,sl in zip(dst.loop_indices,src.loop_indices):target.data[dl].uv=uv.data[sl].uv
 bm=bmesh.new();bm.from_mesh(mesh);assert all(e.is_manifold for e in bm.edges),(o.name,'nonmanifold');volume=bm.calc_volume(signed=True);assert volume>0;bm.free()
 for p,original in zip(mesh.polygons,roof):assert [tuple(mesh.vertices[i].co)for i in p.vertices]==[tuple(old.vertices[i].co)for i in original.vertices]
 o.data=mesh;o['eave_inference']='Narrow hidden roof underside and wall inset only at vertices absent from all source-facing walls; roof and source-facing wall vertices retained. Concealed construction is inferred.'
 rows.append({'source':o['source_node'],'roof_faces_unchanged':len(roof),'fascia_faces':len(boundary),'roof_drop':2.5,'wall_inset':1.5,'closed_manifold':True,'positive_volume':volume})
assert len(rows)==4
bpy.ops.wm.save_as_mainfile(filepath=str(O/'candidate.blend'))

(O/'construction.json').write_text(json.dumps({'status':'PRIVATE_EAVE_CANDIDATE_REQUIRES_SOURCE_REVIEW','input_sha256':h(B),'model_sha256':h(O/'candidate.blend'),'rows':rows,'source_evidence':'eave-source-observations-oct19-v1: exposed red lip is a few native pixels; concealed rear underside and wall setbacks are inferred, not measured','canonical_writes':False,'approval_assumed':False},indent=2)+'\n')
print('EAVE_CANDIDATE_SAVED')

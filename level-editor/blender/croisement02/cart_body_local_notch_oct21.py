"""Seat rigid wreck fragments along source rays without changing their projection."""
import argparse,json,math,sys,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'level-editor/refinement'))
from render_slots import acquire,release
p=argparse.ArgumentParser();p.add_argument('--lane',type=Path,required=True);p.add_argument('--pool',required=True);a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=a.lane;O=B/'notch-local-fracture-v2';O.mkdir(exist_ok=False)
if shutil.disk_usage(O).free<10*1024**3:raise RuntimeError('10 GiB free required')
acquire(directory=a.pool)
try:
 import bpy,numpy as np
 from mathutils import Vector
 from mathutils.bvhtree import BVHTree
 bpy.ops.wm.open_mainfile(filepath=str(B/'gear-contact-input-v1/candidate.blend'));bpy.context.scene.frame_set(100);bpy.context.view_layer.update();gear_names=json.loads((B/'gear-contact-input-v1/body-gear-contact-handoff-v1.json').read_text())['objects'];gear_trees=[BVHTree.FromPolygons([bpy.data.objects[n].matrix_world@v.co for v in bpy.data.objects[n].data.vertices],[list(f.vertices)for f in bpy.data.objects[n].data.polygons])for n in gear_names];bpy.ops.wm.open_mainfile(filepath=str(B/'bearing-joint-contact-v2/candidate.blend'));scene=bpy.context.scene;scene.frame_set(100);bpy.context.view_layer.update();pieces=[o for o in scene.objects if o.type=='MESH'and (o.name.startswith('Retained bed')or o.name.startswith('Forward ')or o.name.startswith('Inferred axle bearing'))];s=math.sin(math.radians(35));c=math.cos(math.radians(35));ray=np.array([0,-c,s]);proj=np.array([[1,0,0],[0,-s,-c]])
 base={o.name:np.array([list(o.matrix_world@v.co)for v in o.data.vertices])for o in pieces};mats={o.name:o.matrix_world.copy()for o in pieces}
 def box(ob,vertices):
  normals=[];normal_matrix=np.linalg.inv(np.array(ob.matrix_world)[:3,:3]).T
  for face in sorted(ob.data.polygons,key=lambda f:f.area,reverse=True):
   n=normal_matrix@np.array(face.normal);length=np.linalg.norm(n)
   if length<1e-10:continue
   n/=length
   if all(abs(n@old)<.99 for old in normals):normals.append(n)
   if len(normals)==2:break
  if len(normals)!=2:raise RuntimeError('No rectangular fragment axes '+ob.name)
  x=normals[0];y=normals[1]-x*(normals[1]@x);y/=np.linalg.norm(y);axes=np.array([x,y,np.cross(x,y)]);center=vertices.mean(0);p=(vertices-center)@axes.T;low=p.min(0);high=p.max(0);return center+((low+high)/2)@axes,axes,(high-low)/2
 boxes={o.name:box(o,base[o.name])for o in pieces}
 def penetrates(a,b):
  ca,aa,ea=a;cb,ab,eb=b;axes=list(aa)+list(ab)+[np.cross(x,y)for x in aa for y in ab];d=cb-ca
  for axis in axes:
   length=np.linalg.norm(axis)
   if length<1e-8:continue
   axis=axis/length;overlap=np.sum(ea*np.abs(aa@axis))+np.sum(eb*np.abs(ab@axis))-abs(d@axis)
   if overlap<=.002:return False
  return True
 # Exact canonical stump triangles, with the existing embedded map wrapper applied by importer.
 before=set(scene.objects);path=B/'input/level-editor/work/active/croisement02/cart-motion-completion-oct13-v1/north-cart/root-stump-transfer-oct20-v1/model.glb';bpy.ops.import_scene.gltf(filepath=str(path));context=[o for o in scene.objects if o not in before]
 for o in context:
  if o.parent not in context:o.location+=Vector((1326,-643,0))
 bpy.context.view_layer.update();stumps=[BVHTree.FromPolygons([o.matrix_world@v.co for v in o.data.vertices],[list(f.vertices)for f in o.data.polygons])for o in context if o.type=='MESH'];stumps+=gear_trees;polys={o.name:[list(f.vertices)for f in o.data.polygons]for o in pieces}
 fixed=[];rows=[]
 # Keep the contiguous bed together, then seat support beams and disconnected wood.
 group=[o for o in pieces if (o.name.startswith('Retained bed')and not o.name.endswith('piece 1'))or o.name.startswith('Inferred axle bearing')]
 def stump_clear(name,t):
  vertices=base[name]+ray*t;tree=BVHTree.FromPolygons([Vector(v)for v in vertices],polys[name]);return all(not tree.overlap(st)for st in stumps)
 from mathutils import Matrix
 floor=min(base[o.name][:,2].min()for o in group if o.name.startswith('Retained bed'))
 import bmesh
 height=22;t=(height-min(base[o.name][:,2].min()for o in group if o.name.startswith('Retained bed')))/s;shift=ray*t
 for o in group:
  mat=mats[o.name].copy();mat.translation+=Vector(shift);o.animation_data_clear();o.matrix_world=mat
 bpy.context.view_layer.update()
 old=scene.objects['Retained bed lane 5 piece 0'];chip=old.copy();chip.data=old.data.copy();scene.collection.objects.link(chip);chip.name='Retained bed lane 5 front hinge chip'
 original_volume=None;volumes=[]
 for ob,normal in [(old,Vector((1,0,0))),(chip,Vector((-1,0,0)))]:
  bm=bmesh.new();bm.from_mesh(ob.data)
  if original_volume is None:original_volume=abs(bm.calc_volume(signed=True))*abs(ob.matrix_world.to_3x3().determinant())
  point=ob.matrix_world.inverted()@Vector((1310,-590,22));localnormal=ob.matrix_world.to_3x3().transposed()@normal
  bmesh.ops.bisect_plane(bm,geom=list(bm.verts)+list(bm.edges)+list(bm.faces),dist=1e-6,plane_co=point,plane_no=localnormal,clear_outer=True)
  faces=bmesh.ops.holes_fill(bm,edges=[e for e in bm.edges if e.is_boundary],sides=0)['faces']
  for f in faces:f.material_index=len(ob.data.materials)-1
  bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));volumes.append(abs(bm.calc_volume(signed=True))*abs(ob.matrix_world.to_3x3().determinant()));assert not any(e.is_boundary for e in bm.edges);bm.to_mesh(ob.data);bm.free();ob.data.update()
 assert abs(sum(volumes)-original_volume)<original_volume*.0001
 group.append(chip)
 bases={o.name:np.array([list(o.matrix_world@v.co)for v in o.data.vertices])for o in group};bmats={o.name:o.matrix_world.copy()for o in group}
 pairs=[(chip.name,[],1310),("Retained bed lane 5 piece 2",['Inferred axle bearing 76 1'],1374)]
 moving=[name for name,_,_ in pairs]+['Inferred axle bearing 76 1'];stable=[o for o in group if o.name not in moving];stable_boxes=[box(o,bases[o.name])for o in stable]
 results=[]
 for name,attached,hingex in pairs:
  candidates=[]
  for degrees in range(-90,91):
   # Fold away from the retained slab around the outer upper/lower edge.
   pivot=Vector((hingex,bases[name][:,1].mean(),height if (degrees>0 if hingex==1310 else degrees<0) else height+5));transform=Matrix.Translation(pivot)@Matrix.Rotation(math.radians(degrees),4,'Y')@Matrix.Translation(-pivot)
   accepted=True;error=0;minz=999
   for item in [name]+attached:
    ob=scene.objects[item];verts=np.array([list(transform@Vector(v))for v in bases[item]]);minz=min(minz,float(verts[:,2].min()))
    if minz<-.001:accepted=False;break
    tree=BVHTree.FromPolygons([Vector(v)for v in verts],[list(f.vertices)for f in ob.data.polygons]);ca,ax,ex=box(ob,bases[item]);rot=np.array(transform)[:3,:3];bb=(np.array(transform@Vector(ca)),ax@rot.T,ex)
    if any(tree.overlap(other)for other in stumps)or any(penetrates(bb,other)for other in stable_boxes):accepted=False;break
    error=max(error,float(np.max(np.abs(verts@proj.T-bases[item]@proj.T))))
   if accepted:candidates.append({'angle':degrees,'min_z':minz,'projection_change':error,'pivot':list(pivot)})
  results.append({'name':name,'attached_bearings':attached,'candidates':sorted(candidates,key=lambda q:q['projection_change'])})
 (O/'report.json').write_text(json.dumps({'original_volume':original_volume,'partition_volume':sum(volumes),'hinges':results},indent=2))
finally:release()

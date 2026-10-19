"""Test a minimal inferred foot inset while preserving accepted native source rays."""
from pathlib import Path
import os,json,hashlib,math,sys
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'foot-ray-diagnosis-oct19-v1';I=L/'eave-continuation-oct19-retry-v1/candidate.blend';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert h(I)=='3d8d4b8c3f227d0b958664ca2a11fe46fed8364fd9c7d64ba8199a0563ba0808'
sys.path.insert(0,str(R/'level-editor/refinement/blender'));from physical_opacity import OpacityRegistry
bpy.ops.wm.open_mainfile(filepath=str(I));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();target=next(o for o in bpy.data.collections['york Working'].all_objects if o.get('source_node')=='building-634');old=[v.co.copy()for v in target.data.vertices];bottom=[]
for p in target.data.polygons:
 a,b,c=[target.matrix_world@target.data.vertices[i].co for i in list(p.vertices)[:3]]
 if (b-a).cross(c-a).normalized().z<-.8:bottom.extend(p.vertices)
bottom=sorted(set(bottom));assert len(bottom)>=4;center=sum((target.matrix_world@old[i]for i in bottom),Vector())/len(bottom)
support=[t for r in json.loads((L/'contact-context-recovered-oct19-v3/geometry.json').read_text())['rows']if r['source']=='building-086'for t in r['triangles']]
def z_at(p):
 zs=[]
 for tri in support:
  a,b,c=map(Vector,tri);u=b-a;v=c-a;det=u.x*v.y-u.y*v.x
  if abs(det)<1e-9:continue
  d=p-a;x=(d.x*v.y-d.y*v.x)/det;y=(u.x*d.y-u.y*d.x)/det
  if x>=-1e-5 and y>=-1e-5 and x+y<=1.00001:zs.append(a.z+x*u.z+y*v.z)
 assert zs;return min(zs,key=lambda z:abs(z-p.z))
def tree():
 verts=[];tris=[];owners=[];opacity=OpacityRegistry()
 for o in bpy.data.collections['york Working'].all_objects:
  if o.type!='MESH' or o.hide_render:continue
  mesh=o.data;offset=len(verts);verts.extend(o.matrix_world@v.co for v in mesh.vertices);mesh.calc_loop_triangles()
  for t in mesh.loop_triangles:tris.append([offset+i for i in t.vertices]);owners.append(o.get('source_node'));opacity.add(o,mesh,t)
 return opacity.wrap(BVHTree.FromPolygons(verts,tris,all_triangles=True)),owners
angle=math.radians(35);toward=Vector((0,-math.cos(angle),math.sin(angle)));down=Vector((0,-math.sin(angle),-math.cos(angle)))
M=R/'level-editor/work/active/york/baseline/masks';mask=json.loads((M/'manifest.json').read_text())['masks'][465];image=bpy.data.images.load(str(M/mask['png']));pixels=list(image.pixels);w,hh=image.size
covered=lambda x,y:0<=x-mask['box_top_left'][0]<w and 0<=y-mask['box_top_left'][1]<hh and pixels[((hh-1-(y-mask['box_top_left'][1]))*w+x-mask['box_top_left'][0])*4]>.5
points=[(x,y)for y in range(429,793)for x in range(374,584)]
def rays():
 t,owners=tree();rows={}
 for x,y in points:
  origin=Vector((x+.5,0,0))+down*(y+.5)+toward*100000;hit=t.ray_cast(origin,-toward)
  rows[x,y]=(owners[hit[2]],hit[0].copy())if hit[2]is not None else(None,None)
 return rows

rows=[]
for source in ['building-634','building-086']:
 ob=next(o for o in bpy.data.collections['york Working'].all_objects if o.get('source_node')==source);mesh=ob.data;mesh.calc_loop_triangles();verts=[ob.matrix_world@v.co for v in mesh.vertices];tr=list(mesh.loop_triangles);t=BVHTree.FromPolygons(verts,[list(x.vertices)for x in tr],all_triangles=True)
 for x,y in [[580,699],[577,703]]:
  origin=Vector((x+.5,0,0))+down*(y+.5)+toward*100000;hit=t.ray_cast(origin,-toward);row={'source':source,'pixel':[x,y],'point':list(hit[0]) if hit[0] is not None else None,'normal':list(hit[1]) if hit[1] is not None else None,'distance':hit[3]}
  if hit[2] is not None:
   p=mesh.polygons[tr[hit[2]].polygon_index];row['polygon']=p.index;row['vertices']=[list(verts[i])for i in p.vertices];row['material']=mesh.materials[p.material_index].name
  rows.append(row)
(O/'report.json').write_text(json.dumps({'rows':rows,'bottom_vertex_ids':bottom},indent=2)+'\n')

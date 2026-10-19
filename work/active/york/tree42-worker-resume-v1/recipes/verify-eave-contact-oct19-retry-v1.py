"""Independent saved eave readback: preserved slopes, closed volumes and actual base support."""
from pathlib import Path
import os,json,hashlib,collections
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy,bmesh
from mathutils import Vector
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';I=L/'eave-continuation-oct19-retry-v1';O=L/'eave-contact-verification-oct19-retry-v1';h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
construction=json.loads((I/'construction.json').read_text());assert h(I/'candidate.blend')==construction['model_sha256'];targets={'building-633','building-634','building-638','building-648','building-649'}
support=[t for r in json.loads((L/'contact-context-recovered-oct19-v3/geometry.json').read_text())['rows']if r['source']=='building-086'for t in r['triangles']]
def height(p,t):
 a,b,c=map(Vector,t);u=b-a;v=c-a;det=u.x*v.y-u.y*v.x
 if abs(det)<1e-9:return None
 d=p-a;x=(d.x*v.y-d.y*v.x)/det;y=(u.x*d.y-u.y*d.x)/det
 return a.z+x*u.z+y*v.z if x>=-1e-5 and y>=-1e-5 and x+y<=1.00001 else None
def read(path):
 bpy.ops.wm.open_mainfile(filepath=str(path));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();result={}
 for o in bpy.data.collections['york Working'].all_objects:
  if o.type!='MESH':continue
  vertices=[o.matrix_world@v.co for v in o.data.vertices];faces=[]
  for p in o.data.polygons:
   v=[vertices[i]for i in p.vertices];n=(v[1]-v[0]).cross(v[2]-v[0]).normalized();faces.append({'v':[list(x)for x in v],'normal_z':n.z,'uv':{u.name:[list(u.data[i].uv)for i in p.loop_indices]for u in o.data.uv_layers},'material':o.data.materials[p.material_index].name})
  result[o.name]={'source':o.get('source_node'),'faces':faces}
 return result
base=read(L/'foundation-continuation-oct19-v1/candidate.blend');current=read(I/'candidate.blend');assert base.keys()==current.keys();rows=[]
for name,row in current.items():
 original=base[name];source=row['source']
 if source not in targets-{'building-638'}:assert row==original,(name,'outside-eave geometry modified')
 else:
  roof=[p for p in original['faces']if p['normal_z']>.15];assert row['faces'][:len(roof)]==roof,(name,'roof geometry/material/UV changed')
 if source not in targets:continue
 bottom=[p for p in row['faces']if p['normal_z']<-.8];samples=[]
 for p in bottom:
  vertices=[Vector(v)for v in p['v']];points=vertices+[sum(vertices,Vector())/len(vertices)]
  for point in points:
   heights=[z for t in support if(z:=height(point,t))is not None];assert heights,(source,'uncovered bottom');gap=min(abs(point.z-z)for z in heights);samples.append(gap)
 assert max(samples)<.02,(source,'saved bottom contact gap',max(samples));obj=bpy.data.objects[name];bm=bmesh.new();bm.from_mesh(obj.data);assert all(e.is_manifold for e in bm.edges);volume=bm.calc_volume(signed=True);assert volume>0;bm.free();rows.append({'source':source,'bottom_samples':len(samples),'max_support_gap':max(samples),'closed_positive_volume':volume})
assert len(rows)==5
(O/'report.json').write_text(json.dumps({'status':'PASS_SAVED_ROOFS_AND_SUPPORT_CONTACT','candidate_sha256':h(I/'candidate.blend'),'rows':rows,'outside_meshes_unchanged':len(current)-4,'limits':['Source pixel and appearance review still required.'],'canonical_writes':False},indent=2)+'\n')

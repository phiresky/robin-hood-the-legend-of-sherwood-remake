"""Read-only saved-scene neighborhood extraction; shared admission required."""
from pathlib import Path
import os,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'contact-context-v1';B=R/'level-editor/work/active/york/restart2/restart212-west-market-frontage-v1';model=B/'two-houses-closed-v101/scene.blend'
assert hashlib.sha256(model.read_bytes()).hexdigest()=='e0bf82428c7954b2a191ef5ceece70b7a9f3efc6ff6697f32e327b45e62b1e83'
import bpy
from mathutils import Vector
bpy.ops.wm.open_mainfile(filepath=str(model));bpy.context.window.scene=bpy.data.scenes['york Refinement'];bpy.context.view_layer.update();targets={f'building-{n}' for n in [633,634,638,648,649]};obs=[o for o in bpy.data.collections['york Working'].all_objects if o.type=='MESH' and not o.hide_render];points=[o.matrix_world@v.co for o in obs if o.get('source_node') in targets for v in o.data.vertices];lo=[min(p[i]for p in points)-60 for i in range(3)];hi=[max(p[i]for p in points)+60 for i in range(3)];rows=[]
for o in obs:
 source=o.get('source_node');corners=[o.matrix_world@Vector(c) for c in o.bound_box]
 if source=='building-650':continue
 if any(max(v[i]for v in corners)<lo[i] or min(v[i]for v in corners)>hi[i]for i in [0,1]):continue
 mesh=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
 try:
  mesh.calc_loop_triangles();v=[o.matrix_world@p.co for p in mesh.vertices];triangles=[]
  for tri in mesh.loop_triangles:
   ps=[v[i]for i in tri.vertices]
   if source not in targets and any(max(p[i]for p in ps)<lo[i] or min(p[i]for p in ps)>hi[i]for i in [0,1]):continue
   triangles.append([list(p)for p in ps])
  if triangles:rows.append({'name':o.name,'source':source,'asset':o.get('asset_group'),'target':source in targets,'triangles':triangles,'matrix_world':[list(r)for r in o.matrix_world]})
 finally:o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()
(O/'geometry.json').write_text(json.dumps({'status':'READ_ONLY_SAVED_NEIGHBORHOOD_EXTRACTED','model_sha256':hashlib.sha256(model.read_bytes()).hexdigest(),'xy_region':[lo[:2],hi[:2]],'rows':rows,'source650_excluded':True,'canonical_writes':False},separators=(',',':'))+'\n');print('EXTRACTED',len(rows),sum(len(x['triangles'])for x in rows),flush=True)

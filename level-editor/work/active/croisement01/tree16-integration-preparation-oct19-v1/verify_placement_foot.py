"""Private candidate export only; authored scenery, never a guessed native obstacle."""
from pathlib import Path
import hashlib,json,sys
import bpy
P=Path(__file__).resolve().parent;W=Path.cwd();B=P.parent/'tree16-root-input-oct19-v1';rel='level-editor/work/active/croisement01/operations/approved-next24-next25-integration-v1/tree16-contrasting-inputs-v3/combined-candidate-v2';model=P/'inferred-foot-contour-filter-repair-oct20-v1/model.blend';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for row in json.loads((B/'transfer.json').read_text())['files']:assert sha(B/row['relative'])==row['sha256']
assert sha(model)=='11a6375ababe77187244e8359446aad160bfe1ebfd7a013c02cb07865fe7acc3'
bpy.ops.wm.open_mainfile(filepath=str(model));objects=[o for o in bpy.context.scene.objects if o.type=='MESH'and not o.hide_render]
assert len(objects)==2 and {o.get('source_node')for o in objects}=={'scenery-tree16-wood','foliage-tree16-inferred-crown'}
for o in objects:
 assert o.get('asset_group')=='croisement01-tree-16'
 assert all(o.get(k)is None for k in ['source_obstacle','mission_patch_profile','obstacle_local_game'])

from mathutils import Vector
import numpy as np,struct
D=bpy.context.evaluated_depsgraph_get();bounds=[o.matrix_world@Vector(v)for o in objects for v in o.evaluated_get(D).bound_box]
lo=Vector(tuple(min(v[i]for v in bounds)for i in range(3)));hi=Vector(tuple(max(v[i]for v in bounds)for i in range(3)));pivot=Vector(((lo.x+hi.x)/2,(lo.y+hi.y)/2,lo.z))
out=P/'export-foot-repair-v1';raw=(out/'model.glb').read_bytes();ln=struct.unpack_from('<I',raw,12)[0];g=json.loads(raw[20:20+ln]);binary=raw[28+ln:];report=[]
for obj in objects:
 part=next(n for n in g['nodes']if n.get('name')==obj['source_node']);nodes=[g['nodes'][i]for i in part.get('children',[])];meshes=[g['meshes'][n['mesh']]for n in nodes if 'mesh'in n]
 if 'mesh'in part:meshes.append(g['meshes'][part['mesh']])
 points=[]
 for mesh in meshes:
  for prim in mesh['primitives']:
   acc=g['accessors'][prim['attributes']['POSITION']];view=g['bufferViews'][acc['bufferView']];assert acc['componentType']==5126 and acc['type']=='VEC3';offset=view.get('byteOffset',0)+acc.get('byteOffset',0);stride=view.get('byteStride',12)
   points.extend(struct.unpack_from('<fff',binary,offset+i*stride)for i in range(acc['count']))
 assert points
 ev=obj.evaluated_get(D);expected=np.array([list(obj.matrix_world@v.co-pivot)for v in ev.data.vertices]);actual=np.array(points)
 assert np.max(np.abs(expected.min(axis=0)-actual.min(axis=0)))<1e-4 and np.max(np.abs(expected.max(axis=0)-actual.max(axis=0)))<1e-4
 report.append({'source_node':obj['source_node'],'local_bounds_exact_within':1e-4,'vertices_before_export':len(expected),'export_vertices_including_seams':len(actual)})
proof={'status':'PASS_PRIVATE_PLACEMENT_BOUNDS','source_model_sha256':sha(model),'glb_sha256':sha(out/'model.glb'),'placement_origin_scene':list(pivot),'source_bounds':{'min':list(lo),'max':list(hi)},'components':report,'requirement':'Apply this full XYZ scene pivot; do not snap buried root minimum to ground. Preserve existing terrain.'}
(out/'placement-proof.json').write_text(json.dumps(proof,indent=2)+'\n');print(json.dumps(proof))

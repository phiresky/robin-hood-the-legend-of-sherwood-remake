from pathlib import Path
import bpy,sys,argparse,json,hashlib,struct
p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path);args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);B=Path(__file__).resolve().parent.parent
def fingerprint():
 rows=[]
 for phase in range(14):
  bpy.context.scene.frame_set(phase*4);bpy.context.view_layer.update();deps=bpy.context.evaluated_depsgraph_get();h=hashlib.sha256();visible=[]
  for obj in sorted(bpy.context.scene.objects,key=lambda o:o.name):
   if obj.type!='MESH' or abs(obj.matrix_world.determinant())<1e-10:continue
   ob=obj.evaluated_get(deps);m=ob.to_mesh();visible.append(obj.name)
   h.update(obj.name.encode())
   for v in m.vertices:h.update(struct.pack('<3d',*(ob.matrix_world@v.co)))
   for poly in m.polygons:h.update(struct.pack('<'+'I'*len(poly.vertices),*poly.vertices));h.update(struct.pack('<I',poly.material_index))
   ob.to_mesh_clear()
  rows.append({'phase':phase,'visible_meshes':visible,'evaluated_geometry_sha256':h.hexdigest()})
 return rows

expected=json.loads((B/'canonical-integration-v1/editable-v3/report.json').read_text());actual=fingerprint()
assert all(len(r['visible_meshes'])==4 for r in actual)
assert all(im.packed_file is not None for im in bpy.data.images if im.source=='FILE'),[(im.name,im.filepath) for im in bpy.data.images if im.source=='FILE' and im.packed_file is None]
# Fingerprints are compared with the exact retained reopen report, never inferred from names.
for key,value in expected.items():
 if isinstance(value,list) and value and isinstance(value[0],dict) and 'evaluated_geometry_sha256' in value[0]:
  assert actual==value,(key,'geometry drift')
  break
else:raise RuntimeError('Retained report lacks expected phase fingerprints')
args.output.parent.mkdir(parents=True,exist_ok=True)
with args.output.open('x') as f:json.dump({'status':'PASS_FINAL_LOCATION_PACKED_EDITABLE_ALL14_PHASES','model_path':bpy.data.filepath,'phases':actual,'external_images':0},f,indent=2)

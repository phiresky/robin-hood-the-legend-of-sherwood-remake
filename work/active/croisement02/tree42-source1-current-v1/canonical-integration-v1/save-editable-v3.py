from pathlib import Path
import sys,hashlib,json,struct,importlib.util
import bpy
R=Path.cwd();S=R/'level-editor/refinement/render_slots.py';spec=importlib.util.spec_from_file_location('slots',S);slots=importlib.util.module_from_spec(spec);spec.loader.exec_module(slots);slots.acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
O=Path(__file__).resolve().parent/'editable-v3';assert not O.exists();O.mkdir();P=Path(__file__).resolve().parent/'packed-v3/model.glb';bpy.ops.wm.read_factory_settings(use_empty=True);bpy.context.scene.render.fps=25;bpy.ops.import_scene.gltf(filepath=str(P));bpy.context.scene.render.fps=25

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
before=fingerprint();assert all(len(r['visible_meshes'])==4 for r in before),before
bpy.context.scene.frame_set(0);bpy.ops.file.pack_all();bpy.ops.wm.save_as_mainfile(filepath=str(O/'model.blend'));bpy.ops.wm.open_mainfile(filepath=str(O/'model.blend'));after=fingerprint();assert before==after
report={'status':'PASS_EDITABLE_SAVE_REOPEN_ALL14_PHASE_EVALUATED_GEOMETRY','source_model_sha256':hashlib.sha256(P.read_bytes()).hexdigest(),'blend_sha256':hashlib.sha256((O/'model.blend').read_bytes()).hexdigest(),'rows':after,'all_images_packed':all(i.packed_file is not None for i in bpy.data.images if i.source=='FILE'),'limitations':['Evaluated mesh reopen equality; final export roundtrip and actual GPU comparison remain separate.']};assert report['all_images_packed'];(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status'])

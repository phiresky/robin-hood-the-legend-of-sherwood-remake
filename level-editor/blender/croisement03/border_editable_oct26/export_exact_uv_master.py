from pathlib import Path
import sys,json,hashlib,bpy,numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parent))
from material_guard import material_state
master,output,sidecar=map(Path,sys.argv[sys.argv.index('--')+1:]);bpy.ops.wm.open_mainfile(filepath=str(master));contract=json.loads(bpy.data.texts['rh_exact_export_contract.json'].as_string());assert not list(bpy.data.libraries)
assert material_state()==contract['blender_material_baseline'], 'Editable material/image state changed; review and refresh the export contract instead of restoring stale material metadata.'
for name,matrix in contract['transform_baselines'].items():assert list(map(list,bpy.data.objects[name].matrix_local))==matrix,name
rows=[]
for record in contract['uv_records']:
 obj=bpy.data.objects[record['mesh']];me=obj.data;current=np.empty(len(me.loops)*2,np.float32);me.uv_layers.active.data.foreach_get('uv',current);baseline=np.empty_like(current);me.attributes['rh_imported_uv_baseline'].data.foreach_get('vector',baseline);assert np.array_equal(current,baseline),obj.name;exact=np.empty_like(current);me.attributes['rh_exact_gltf_uv'].data.foreach_get('vector',exact);exact=exact.reshape(-1,2);materials={}
 for polygon in me.polygons:
  assert len(polygon.vertices)==3;name=me.materials[polygon.material_index].name;materials.setdefault(name,[]).extend(exact[list(polygon.loop_indices)].tolist())
 rows.append({'mesh':obj.name,'materials':materials})
images=[]
for image in bpy.data.images:
 if image.users and image.source=='FILE':assert image.packed_file is not None;images.append({'name':image.name,'size':list(image.size),'packed_sha256':hashlib.sha256(bytes(image.packed_file.data)).hexdigest()})
bpy.ops.export_scene.gltf(filepath=str(output),export_format='GLB',export_extras=True,export_yup=True,export_normals=False,export_materials='EXPORT',export_image_format='AUTO',export_cameras=False,export_lights=False)
sidecar.write_text(json.dumps({'contract':contract,'actual_saved_uv':rows,'packed_images':images,'master_sha256':hashlib.sha256(master.read_bytes()).hexdigest(),'raw_export_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'active_uvs_and_transforms_match_saved_baseline':True},indent=2)+'\n')

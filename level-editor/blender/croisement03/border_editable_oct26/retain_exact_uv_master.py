from pathlib import Path
import sys,json,hashlib,bpy,numpy as np
L=Path(__file__).resolve().parent;sys.path.insert(0,str(L));import glbio
from material_guard import material_state
source,master,out=map(Path,sys.argv[sys.argv.index('--')+1:]);doc,raw=glbio.load(source);bpy.ops.wm.open_mainfile(filepath=str(master));records=[]
for mesh in doc['meshes']:
 obj=bpy.data.objects[mesh['name']];me=obj.data;assert all(len(p.vertices)==3 for p in me.polygons);exact=np.zeros((len(me.loops),2),np.float32);by_material={doc['materials'][p['material']]['name']:p for p in mesh['primitives']};counters={name:0 for name in by_material}
 for polygon in me.polygons:
  name=me.materials[polygon.material_index].name;primitive=by_material[name];indices=glbio.accessor(doc,raw,primitive['indices']).reshape(-1,3);uv=glbio.accessor(doc,raw,primitive['attributes']['TEXCOORD_0']);face=counters[name];exact[list(polygon.loop_indices)]=uv[indices[face]];counters[name]+=1
 for name,p in by_material.items():assert counters[name]*3==len(glbio.accessor(doc,raw,p['indices']))
 actual=np.empty(len(me.loops)*2,np.float32);me.uv_layers.active.data.foreach_get('uv',actual);actual=actual.reshape(-1,2);expected=exact.copy();expected[:,1]=1-expected[:,1];assert np.allclose(actual,expected,rtol=0,atol=1e-7),(mesh['name'],float(abs(actual-expected).max()))
 for name,values in [('rh_exact_gltf_uv',exact),('rh_imported_uv_baseline',actual)]:
  attribute=me.attributes.new(name=name,type='FLOAT2',domain='CORNER');attribute.data.foreach_set('vector',values.ravel())
 records.append({'mesh':mesh['name'],'loops':len(me.loops),'exact_gltf_uv_sha256':hashlib.sha256(exact.tobytes()).hexdigest(),'imported_uv_sha256':hashlib.sha256(actual.tobytes()).hexdigest()})
metadata={'original_nodes':doc['nodes'],'original_scenes':doc['scenes'],'original_materials':doc['materials'],'original_textures':doc['textures'],'original_samplers':doc.get('samplers',[]),'transform_baselines':{o.name:list(map(list,o.matrix_local))for o in bpy.context.scene.objects},'uv_records':records,'blender_material_baseline':material_state(),'source_glb_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'contract':'Export actual saved geometry. Exact CORNER UV attributes preserve protected glTF coordinates lost by Blender V flipping; require active UV equals saved baseline before restoring these precision bits. Restore original fixed scaffold transforms only when actual editable transforms equal saved baselines.'};text=bpy.data.texts.new('rh_exact_export_contract.json');text.write(json.dumps(metadata,indent=2));bpy.context.preferences.filepaths.save_version=0;bpy.ops.wm.save_as_mainfile(filepath=str(out),compress=True);print('EXACT_UV_MASTER_SAVED',records)

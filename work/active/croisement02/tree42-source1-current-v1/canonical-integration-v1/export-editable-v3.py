from pathlib import Path
import json,hashlib,sys
import bpy
R=Path.cwd();sys.path.insert(0,str(R/'level-editor/refinement'));import render_slots
render_slots.acquire(directory='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/work/needs-review/lincoln-refinement/render-slots')
I=Path(__file__).resolve().parent;O=I/'editable-export-v3';O.mkdir(exist_ok=False);P=I/'editable-v3/model.blend';expected=json.loads((I/'editable-v3/report.json').read_text())['blend_sha256'];assert hashlib.sha256(P.read_bytes()).hexdigest()==expected;bpy.ops.wm.open_mainfile(filepath=str(P));bpy.context.scene.frame_set(0);bpy.context.view_layer.update();before=[]
for o in bpy.context.scene.objects:
 if o.animation_data:before.append({'object':o.name,'action':o.animation_data.action.name if o.animation_data.action else None,'tracks':[{'name':t.name,'strips':[s.name for s in t.strips]}for t in o.animation_data.nla_tracks]})
props=set(bpy.ops.export_scene.gltf.get_rna_type().properties.keys());args={'filepath':str(O/'model.glb'),'export_format':'GLB','export_yup':True,'export_extras':True,'export_animations':True,'export_animation_mode':'NLA_TRACKS','export_frame_range':False,'export_force_sampling':False,'export_materials':'EXPORT','export_image_format':'AUTO','export_apply':False}
assert all(k in props for k in args),set(args)-props;bpy.ops.export_scene.gltf(**args);out=O/'model.glb';report={'status':'EXPORTED_PENDING_SEMANTIC_VERIFICATION','source_blend_sha256':expected,'model_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'export_options':args,'animation_inventory':before};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status'],out.stat().st_size)

"""Retain a packed editable import of the exact approved Tree18 runtime model."""
import sys,json,hashlib,shutil
from pathlib import Path
import bpy
model,approval,manifest,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();assert pool.name=='render-slots'and pool.parent.name=='lincoln-refinement';root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'))
from render_slots import acquire,release
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();pin=sha(model);receipt=json.loads(approval.read_text());card=next(c for c in receipt['cards']if c['id']=='croisement03-tree18-generated-foliage');assert receipt['status']=='approved';assert sha(manifest)==receipt['manifest_sha256'];frozen=json.loads(manifest.read_text());assert str(model.resolve()) in card['models'];assert frozen['source_pins'][str(model.resolve())]==pin,'Frozen manifest must bind exact model hash'
def guard():
 assert sha(model)==pin
 assert int(next(l.split()[1]for l in Path('/proc/meminfo').read_text().splitlines()if l.startswith('MemAvailable:')))*1024>=10*1024**3
 assert shutil.disk_usage(out.parent).free>=10*1024**3
guard();acquire(directory=pool)
try:
 guard();bpy.ops.wm.read_factory_settings(use_empty=True);bpy.ops.import_scene.gltf(filepath=str(model.resolve()));bpy.context.view_layer.update();bpy.ops.file.pack_all();out.mkdir();target=out/'tree18-approved-editable.blend';bpy.ops.wm.save_as_mainfile(filepath=str(target.resolve()));bpy.ops.wm.open_mainfile(filepath=str(target.resolve()));images=[{'name':im.name,'size':list(im.size),'packed':bool(im.packed_file),'source':im.source}for im in bpy.data.images if im.source!='VIEWER'];assert all(im['packed']for im in images);meshes=[{'name':o.name,'vertices':len(o.data.vertices),'faces':len(o.data.polygons),'uv_layers':[u.name for u in o.data.uv_layers]}for o in bpy.context.scene.objects if o.type=='MESH'];actions=[a.name for a in bpy.data.actions];assert meshes and actions;guard();(out/'editable-reopen.json').write_text(json.dumps({'status':'PASS_PACKED_EDITABLE_REOPEN','approved_glb':str(model.resolve()),'approved_glb_sha256':pin,'approval':str(approval.resolve()),'approval_sha256':sha(approval),'blend_sha256':sha(target),'mesh_objects':meshes,'images':images,'actions':actions,'limits':['Retained editable import; approved original GLB remains publication authority.','No re-export or runtime material consolidation inferred.','Whole-map integration and placement require current canonical inputs.']},indent=2)+'\n');print({'meshes':len(meshes),'images':len(images),'actions':len(actions),'blend':str(target)})
finally:release()

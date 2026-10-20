"""Inspect transferred editable sources without resolving external image paths."""
import sys,json,hashlib
from pathlib import Path
import bpy
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
base,out,pool=map(Path,sys.argv[sys.argv.index('--')+1:]);assert not out.exists();acquire(directory=pool)
try:
 rows=[]
 for name in ['tree12-approved-wood-texture-v1','tree13-approved-wood-texture-v2','tree14-approved-wood-texture-v1']:
  p=base/name/'source-restored-fill-v1/worker.blend';bpy.ops.wm.open_mainfile(filepath=str(p.resolve()),load_ui=False);assert not bpy.data.libraries,'Linked libraries require explicit transfer';images=[]
  for im in bpy.data.images:
   if im.name in ['Render Result','Viewer Node']:continue
   packed=im.packed_file
   images.append({'name':im.name,'source':im.source,'path':im.filepath,'packed':bool(packed),'packed_sha256':hashlib.sha256(packed.data).hexdigest()if packed else None,'packed_bytes':packed.size if packed else None})
  rows.append({'source':str(p),'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'objects':[{'name':o.name,'type':o.type,'vertices':len(o.data.vertices)if o.type=='MESH'else None,'rendered':not o.hide_render}for o in bpy.data.objects],'images':images,'external_images':[i for i in images if not i['packed']]})
 out.write_text(json.dumps({'status':'EDITABLE_DATABLOCKS_REOPENED_NO_EXTERNAL_IMAGE_LOAD','rows':rows},indent=2)+'\n');print([(r['source'],len(r['objects']),len(r['images']),len(r['external_images']))for r in rows])
finally:release()

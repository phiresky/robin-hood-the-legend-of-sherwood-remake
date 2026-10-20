from pathlib import Path
import os,sys,json,hashlib
assert os.environ.get('YORK_PORTABLE_EXPORT_ADMITTED')=='1'
import bpy
bundle=Path(sys.argv[sys.argv.index('--')+1]).resolve();aid=sys.argv[-2];out=Path(sys.argv[-1]).resolve();manifest=json.loads((bundle/'portable-manifest.json').read_text());row=next(r for r in manifest['assets']if r['asset_id']==aid);worker=bundle/row['editable']['path'];assert hashlib.sha256(worker.read_bytes()).hexdigest()==row['editable']['sha256'];sys.path[:0]=[str(bundle/'tools/refinement'),str(bundle/'tools/refinement/blender')]
from export_editor import export_editor
bpy.ops.wm.open_mainfile(filepath=str(worker))
for im in bpy.data.images:
 if im.type=='IMAGE' and im.size[0]:assert im.packed_file is not None,im.name
export_editor('york',out/'model.glb',aid)
assert hashlib.sha256(worker.read_bytes()).hexdigest()==row['editable']['sha256']
(out/'reproduction.json').write_text(json.dumps({'asset_id':aid,'editable_sha256':row['editable']['sha256'],'export_sha256':hashlib.sha256((out/'model.glb').read_bytes()).hexdigest(),'scope':'Fresh export from retained packed editable; semantic comparison required before replacing published bytes.','external_images':False},indent=2)+'\n')

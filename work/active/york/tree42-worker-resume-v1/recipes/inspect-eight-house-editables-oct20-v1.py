"""Inspect approved editable dependencies without writing model files."""
from pathlib import Path
import json,hashlib,os
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
import bpy
L=Path.cwd()/'work/active/york/tree42-worker-resume-v1';O=L/'eight-house-editable-inspection-oct20-v1';source=L/'eight-house-integration-scope-oct20-v1/retained-input-validation.json';rows=[]
for row in json.loads(source.read_text())['files']:
 if not row['path'].endswith('.blend'):continue
 p=Path(row['staged_path']);assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'];bpy.ops.wm.open_mainfile(filepath=str(p.resolve()));images=[]
 for im in bpy.data.images:
  if im.source in ['GENERATED','VIEWER']:continue
  packed=bool(im.packed_file or len(im.packed_files));images.append({'name':im.name,'source':im.source,'filepath':im.filepath,'packed':packed,'size':list(im.size),'available':packed})
 libraries=[{'filepath':lib.filepath,'packed':bool(lib.packed_file)}for lib in bpy.data.libraries]
 rows.append({'asset':row['asset'],'worker_sha256':row['sha256'],'images':images,'external_libraries':libraries,'all_images_packed':all(x['packed']for x in images),'no_external_libraries':not libraries,'mesh_count':sum(o.type=='MESH'for o in bpy.data.objects)})
(O/'report.json').write_text(json.dumps({'status':'PASS_SELF_CONTAINED_EDITABLES'if all(r['all_images_packed']and r['no_external_libraries']for r in rows)else'HOLD_EXTERNAL_DEPENDENCIES','assets':rows,'writes_to_models':False},indent=2)+'\n');print('Inspected',len(rows),'saved editable workers')

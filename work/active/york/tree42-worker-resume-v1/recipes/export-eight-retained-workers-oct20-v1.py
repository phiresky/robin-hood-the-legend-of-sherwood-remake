from pathlib import Path
import os,sys,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';S=L/'eight-house-integration-scope-oct20-v1';O=L/'eight-house-retained-export-oct20-v1';sys.path[:0]=[str(R/'level-editor/refinement'),str(R/'level-editor/refinement/blender')]
import bpy
from export_editor import export_editor
rows=[]
for row in json.loads((S/'retained-input-validation.json').read_text())['files']:
 if not row['path'].endswith('.blend'):continue
 worker=R/row['staged_path'];assert hashlib.sha256(worker.read_bytes()).hexdigest()==row['sha256'];bpy.ops.wm.open_mainfile(filepath=str(worker));target=O/row['asset']/'model.glb';target.parent.mkdir(parents=True,exist_ok=False);export_editor('york',target,row['asset']);assert hashlib.sha256(worker.read_bytes()).hexdigest()==row['sha256'];rows.append({'asset':row['asset'],'worker_sha256':row['sha256'],'export_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'path':str(target)})
(O/'report.json').write_text(json.dumps({'status':'FRESH_EXPORTS_REQUIRE_SURFACE_EQUIVALENCE','rows':rows,'canonical_writes':False},indent=2)+'\n')

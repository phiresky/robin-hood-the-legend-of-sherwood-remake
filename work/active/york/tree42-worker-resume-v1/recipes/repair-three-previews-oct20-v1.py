from pathlib import Path
import os,sys,json,hashlib
assert os.environ.get('YORK_SAVED_READBACK_ADMITTED')=='1'
R=Path.cwd();L=R/'work/active/york/tree42-worker-resume-v1';O=L/'three-preview-repair-oct20-v1';D=O/'3d-assets'
sys.path.insert(0,str(R/'level-editor/refinement/blender'))
import lossy_assets
pins={str(p):hashlib.sha256(p.read_bytes()).hexdigest()for p in D.rglob('*')if p.is_file()and p.name!='index.json'}
report=lossy_assets.refresh_derivatives(D,O/'validation')
for p,expected in pins.items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==expected,p
(O/'report.json').write_text(json.dumps({'status':'DERIVED_PRIVATE_ONLY','report':report,'source_pins':pins},indent=2)+'\n')

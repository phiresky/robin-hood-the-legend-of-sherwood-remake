from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent;S=I/'eight-mission-browser-v4';O=I/'library-browser-v1';O.mkdir(exist_ok=False);shutil.copytree(S/'root-input',O/'root-input')
for name in ['editor.tsx','admit.py','shared_admission.py']:shutil.copyfile(S/name,O/name)
for src,dst in [('library-check-v1.js','check.js'),('library-reload-check-v1.js','reload-check.js'),('library-run-v1.mjs','run.mjs')]:shutil.copyfile(I/src,O/dst)
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
L=I/'publication-v3/library/3d-assets/croisement02/croisement02-tree-42';(O/'config.json').write_text(json.dumps({'static_model_sha256':h(L/'model.glb'),'descriptor_sha256':h(L/'asset.json'),'lossy_sha256':h(L/'lossy.glb')},indent=2)+'\n');pins={str(p.relative_to(O)):h(p)for p in O.rglob('*')if p.is_file()};(O/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(O/'admit.py')

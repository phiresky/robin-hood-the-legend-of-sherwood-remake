from pathlib import Path
import json,hashlib,shutil
R=Path.cwd();I=Path(__file__).resolve().parent;O=I/'eight-mission-browser-v3';O.mkdir(exist_ok=False);inputs=I/'publication-v3/root-browser-input-v1';assert(inputs/'report.json').is_file();shutil.copytree(inputs,O/'root-input');runtime=json.loads((inputs/'runtime.json').read_text())['root']
for source,dest in [(I/'eight-mission-run-v3.mjs','run.mjs'),(I/'eight-mission-check-v3.js','check.js'),(I/'publication-v3/eight-mission-config-v1.json','config.json'),(I/'packed-gpu-proof-v3/admit.py','admit.py'),(I/'packed-gpu-proof-v3/shared_admission.py','shared_admission.py')]:shutil.copyfile(source,O/dest)
s=(I.parent.parent/'tree42-native-package-v1/runner-input/editor.tsx').read_text().replace('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/',runtime+'/');(O/'editor.tsx').write_text(s)
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
pins={str(p.relative_to(O)):h(p)for p in O.rglob('*')if p.is_file()};(O/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(O/'admit.py')

from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent
for source,dest,run in [('eight-mission-browser-v4','eight-mission-browser-v5','eight-mission-run-v5.mjs'),('library-browser-v1','library-browser-v2','library-run-v2.mjs')]:
 S=I/source;O=I/dest;O.mkdir(exist_ok=False);shutil.copytree(S/'root-input',O/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js']:
  shutil.copyfile(S/name,O/name)
 if (S/'reload-check.js').is_file():shutil.copyfile(S/'reload-check.js',O/'reload-check.js')
 shutil.copyfile(I/run,O/'run.mjs');shutil.copyfile(I/'browser-dependencies-v1.mjs',O/'browser-dependencies.mjs')
 pins={str(p.relative_to(O)):hashlib.sha256(p.read_bytes()).hexdigest()for p in O.rglob('*')if p.is_file()};(O/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(O/'admit.py')

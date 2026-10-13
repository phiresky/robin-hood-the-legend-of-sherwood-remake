from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent
plugin="{name:'tree42-packet-production-dependencies',enforce:'pre',async resolveId(source,importer){if(importer?.startsWith(packet+'/')&&!source.startsWith('.')&&!source.startsWith('/')&&!source.startsWith('\\0'))return this.resolve(source,join(root,'level-editor/app/src/Editor3D.tsx'),{skipSelf:true});return null}}"
for source,dest in [('eight-mission-browser-v7','eight-mission-browser-v8'),('library-browser-v4','library-browser-v5')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 p=D/'run.mjs';s=p.read_text();assert 'plugins:[' in s;s=s.replace('plugins:[','plugins:['+plugin+',',1);p.write_text(s)
 p=D/'preflight.mjs';s=p.read_text().replace('server:{watch:null','plugins:['+plugin+'],server:{watch:null');p.write_text(s)
 pins={str(p.relative_to(D)):hashlib.sha256(p.read_bytes()).hexdigest()for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'preflight.mjs')

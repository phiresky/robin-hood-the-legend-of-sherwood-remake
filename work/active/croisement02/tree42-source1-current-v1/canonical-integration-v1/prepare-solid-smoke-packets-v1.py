from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent;reference=(I/'solid-smoke-source-v1/run.mjs').read_text();route=reference[reference.index("if(p==='/solid-startup-smoke')"):reference.index("if(p==='/')")];start=reference.index("await command('Page.navigate',{url:origin+'/solid-startup-smoke'});");end=reference.index("await command('Page.navigate',{url:origin});",start);smoke=reference[start:end]
for source,dest in [('eight-mission-browser-v14','eight-mission-browser-v15'),('library-browser-v11','library-browser-v12')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 shutil.copyfile(I/'solid-smoke-source-v1/startup-smoke.tsx',D/'startup-smoke.tsx');p=D/'run.mjs';s=p.read_text();s=s.replace("if(p==='/'){",route+"if(p==='/'){");s=s.replace("await command('Page.navigate',{url:origin});",smoke+"await command('Page.navigate',{url:origin});",1);s=s.replace("if(!f.startsWith(root+'/'))return null;","if(f===join(packet,'startup-smoke.tsx'))return(await readPin({path:f,sha256:pins['startup-smoke.tsx']})).toString();if(!f.startsWith(root+'/'))return null;");p.write_text(s)
 p=D/'preflight.mjs';s=p.read_text().replace("queue=['/@fs'+join(packet,'editor.tsx')]","queue=['/@fs'+join(packet,'startup-smoke.tsx'),'/@fs'+join(packet,'editor.tsx')]");p.write_text(s)
 pins={str(p.relative_to(D)):hashlib.sha256(p.read_bytes()).hexdigest()for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')

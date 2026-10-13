from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent
for source,dest in [('eight-mission-browser-v8','eight-mission-browser-v9'),('library-browser-v5','library-browser-v6')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 p=D/'run.mjs';s=p.read_text();s=s.replace("let ws,id=0,log='';","let ws,id=0,log='';const diagnosticEvents=[];")
 anchor="await socketOpen(ws,{timeoutMs:10000});"
 assert anchor in s;s=s.replace(anchor,anchor+"ws.addEventListener('message',event=>{const message=JSON.parse(event.data);if(['Runtime.exceptionThrown','Runtime.consoleAPICalled','Log.entryAdded','Network.loadingFailed','Network.responseReceived'].includes(message.method))diagnosticEvents.push(message)});await command('Network.enable');await command('Log.enable');")
 s=s.replace("await evaluate('location.href='+JSON.stringify(origin));","await command('Page.navigate',{url:origin});")
 s=s.replace("finally{ws?.close();", "finally{await writeFile(join(out,'cdp-diagnostics.json'),JSON.stringify(diagnosticEvents,null,2));ws?.close();")
 p.write_text(s)
 pins={str(p.relative_to(D)):hashlib.sha256(p.read_bytes()).hexdigest()for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')

"""Root-only bounded browser runner with private port/profile and shared admission."""
import sys,json,hashlib,shutil,os,signal,subprocess,time,urllib.request,socket
from pathlib import Path
packet=Path(sys.argv[1]).resolve();cfg=json.loads((packet/'manifest.json').read_text());root=Path(cfg['root']);sys.path.insert(0,str(root/'level-editor/refinement'));from render_slots import acquire,release
out=packet/'browser-result';assert not out.exists(),'Never overwrite a previous run';procs=[];logs=[]
def check():
 mem={l.split(':')[0]:int(l.split()[1])*1024 for l in Path('/proc/meminfo').read_text().splitlines()};assert mem['MemAvailable']>=10*1024**3;assert shutil.disk_usage(packet).free>=10*1024**3
 for p,h in cfg['pins'].items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h,p
check();acquire(directory=Path(cfg['pool']))
try:
 check();s=socket.socket();s.bind(('127.0.0.1',cfg['port']));s.close();out.mkdir();env=os.environ.copy();env['EDITOR_LIBRARY']=cfg['library'];log=(out/'vite.log').open('w');logs.append(log);server=subprocess.Popen(['pnpm','--filter','app','exec','vite','--host','127.0.0.1','--port',str(cfg['port']),'--strictPort'],cwd=root/'level-editor',env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);procs.append(server);url=f'http://127.0.0.1:{cfg["port"]}'
 for i in range(120):
  assert server.poll()is None,'Private Vite server exited'
  try:
   with urllib.request.urlopen(url+'/tests/croisement03-native-receiver.html',timeout=1)as r:assert r.status==200
   break
  except OSError:time.sleep(.5)
 else:raise RuntimeError('Private server startup deadline')
 env.update(CHROME='chromium',TEST_PAGE='croisement03-native-receiver.html',TEST_QUERY='?config=/@fs/'+str(packet/'config.json'),TEST_TIMEOUT='240000',TEST_EVALUATE_TIMEOUT='30000',TEST_ARTIFACT_DIR=str(out/'phases'),TEST_PROGRESS='1');log=(out/'browser.log').open('w');logs.append(log);browser=subprocess.Popen(['node',str(packet/'run.mjs'),url],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True);procs.append(browser);code=browser.wait(timeout=300);assert code==0,'Browser failed; inspect browser.log';assert len(list((out/'phases').glob('phase-*.png')))==14;check();(out/'receipt.json').write_text(json.dumps({'status':'BROWSER_PASS_REQUIRES_ROOT_VISUAL_REVIEW','pins':cfg['pins'],'phases':14,'limits':['Source-ordered preview, not physical-depth correction or geometry completion']},indent=2)+'\n')
finally:
 for p in reversed(procs):
  if p.poll()is None:
   os.killpg(p.pid,signal.SIGTERM)
   try:p.wait(timeout=10)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10)
 for log in logs:log.close()
 release()

from pathlib import Path
import argparse,hashlib,importlib.util,json,os,shutil,signal,subprocess,sys
p=argparse.ArgumentParser();p.add_argument('--asset',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--pool',type=Path,required=True);p.add_argument('--verify-only',action='store_true');a=p.parse_args();bundle=Path(__file__).resolve().parents[1];manifest=json.loads((bundle/'portable-manifest.json').read_text());assert a.asset in {r['asset_id']for r in manifest['assets']};output=a.output.resolve();assert not output.exists();assert a.pool.is_dir() and all((a.pool/f'{i}.lock').exists()for i in range(4)),'Pass the existing shared pool; never create a private pool'
for row in manifest['files']:
 f=bundle/row['path'];assert f.resolve().is_relative_to(bundle);assert hashlib.sha256(f.read_bytes()).hexdigest()==row['sha256'],str(f)
if a.verify_only:print('PORTABLE_BUNDLE_HASHES_PASS');raise SystemExit(0)
s=importlib.util.spec_from_file_location('admission',bundle/'portable-tools/shared_admission.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);events=[];child=None;output.mkdir(parents=True)
def event(name,detail):
 events.append({'event':name,'detail':detail});(output/'admission.json').write_text(json.dumps(events,indent=2)+'\n');print(name,detail,flush=True)
def ready():
 ok,d=m.resources_ready();d['free_bytes']=shutil.disk_usage(output).free;return ok and d['free_bytes']>=10*1024**3,d
def stop(sig,frame):
 if child is not None and child.poll() is None:os.killpg(child.pid,sig);child.wait()
 raise SystemExit(128+sig)
signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop);handles=m.acquire_exclusive(a.pool.resolve(),4,ready,event)
try:
 cmd=['/usr/bin/blender','--background','--threads','2','--python-exit-code','1','--python',str(bundle/'portable-tools/export.py'),'--',str(bundle),a.asset,str(output)]
 with (output/'blender.log').open('x')as log:child=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'YORK_PORTABLE_EXPORT_ADMITTED':'1'},pass_fds=tuple(f.fileno()for f in handles),start_new_session=True);code=child.wait();event('terminal',{'exit_code':code})
finally:
 for f in handles:f.close()
 event('released',{})
raise SystemExit(code)

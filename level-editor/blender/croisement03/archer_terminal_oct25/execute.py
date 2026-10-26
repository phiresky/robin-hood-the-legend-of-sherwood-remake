"""Root-only durable correction transaction; default is read-only validation against staged overrides."""
from pathlib import Path
import argparse,ast,hashlib,importlib.util,json,os,shutil,subprocess,sys
W=Path(__file__).resolve().parent;sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None;load=lambda p:json.loads(Path(p).read_text())
def dump(p,x):Path(p).write_text(json.dumps(x,indent=2)+'\n')
def module(name,p):s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');ap.add_argument('--root-reviewed',action='store_true');ap.add_argument('--readers-quiescent',action='store_true');ap.add_argument('--rollback',action='store_true');a=ap.parse_args();plan=load(W/'plan.json');pins=load(W/'executor-pins.json');lib=Path(plan['library']);root=lib.parents[1]
 for p,h in pins.items():assert sha(p)==h,p
 core=module('terminal_core',W/'core/transaction.py');core.L=lib;core.R=root;src=W/'core/restart44_static_transaction.py';selected=[n for n in ast.parse(src.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in ['verify','commit']];assert len(selected)==2;ns={'Path':Path,'core':core,'require':core.require,'sha':core.sha,'dump':core.durable_json,'os':os};exec(compile(ast.Module(body=selected,type_ignores=[]),str(src),'exec'),ns);rowsmod=module('terminal_rows',W/'shared_rows.py')
 def verify(rows,before=True):
  for p,h in pins.items():assert sha(p)==h,p
  for p,h in plan['protected'].items():assert sha(p)==h,p
  for r in rows:
   target=Path(r['target']);assert not target.is_symlink();assert target.is_relative_to(lib/'mission-states') or target.is_relative_to(Path(plan['final']));assert sha(target)==(r['old_sha256'] if before else r['new_sha256']),str(target);assert sha(r['source'])==r['new_sha256'],r['source']
 def runtime():return {str(p):sha(p) for directory in ['app/src','shared/src'] for p in (lib.parent/directory).rglob('*') if p.is_file() and '.test.' not in p.name}
 def validate(rows,tag,overlay):
  before=runtime();overrides={r['target']:r['source'] for r in rows} if overlay else {};dump(W/(tag+'-overrides.json'),overrides);env=dict(os.environ);env['C3_TERMINAL_VALIDATION_OVERRIDES']=str(W/(tag+'-overrides.json'));subprocess.run(['node',str(W/'validate.mjs'),str(lib),str(W/'plan.json'),str(W/(tag+'-validation.json'))],check=True,cwd=lib.parent,env=env);assert runtime()==before,'Runtime changed during loader validation'
 if a.rollback:
  assert a.root_reviewed
  with core.locked():
   j=load(W/'transaction/journal.json');assert j['plan_sha256']==sha(W/'plan.json');core.restore(j['files'],W/'transaction',j)
  print('ROLLED_BACK');return
 if not a.apply:
  rows=rowsmod.seal(plan,W/'dry-run-seal');verify(rows);validate(rows,'dry-run',True);dump(W/'dry-run.json',{'status':'DRY_RUN_PASS','records':len(rows),'canonical_writes':False,'plan_sha256':sha(W/'plan.json')});print('DRY_RUN_PASS');return
 assert a.root_reviewed and a.readers_quiescent,'Root review and quiescent readers required';assert not (W/'transaction/journal.json').exists(),'Preserve prior attempt; prepare a fresh transaction'
 with core.locked():
  rows=rowsmod.seal(plan,W/'seal');verify(rows);reserve=sum(Path(r['source']).stat().st_size+(Path(r['target']).stat().st_size if Path(r['target']).exists() else 0) for r in rows);assert shutil.disk_usage(lib).free>reserve+10*1024**3
  for r in rows:Path(r['target']).parent.mkdir(parents=True,exist_ok=True)
  def pre():verify(rows)
  def post():verify(rows,False);validate(rows,'installed',False)
  ns['commit'](rows,W/'transaction',sha(W/'plan.json'),pre,post);dump(W/'installed.json',{'status':'INSTALLED_ARCHER02_TERMINAL_CORRECTION_BROWSER_PENDING','records':len(rows),'plan_sha256':sha(W/'plan.json'),'geometry_textures_unchanged':True})
 print('INSTALLED_ARCHER02_TERMINAL_CORRECTION_BROWSER_PENDING')
if __name__=='__main__':main()

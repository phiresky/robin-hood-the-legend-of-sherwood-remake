"""Root-only three-entrypoint installation. Default preflight is read-only."""
from pathlib import Path
import argparse,contextlib,fcntl,hashlib,importlib.util,json
D=Path(__file__).resolve().parent
ALLOWED={'export_tree42_motion.py','reproduce_static.py','retained-editables.json'}
MOTION='c3e6cb47c222bd19908a8a505fb9d6cad6de32a14d8f1ba54cc6dcf013358602'
STATIC='1aaf98d1666c77d6ae8578c710b28631e527319e49972720b22f1a37c653cd4a'
def require(ok,message):
 if not ok:raise RuntimeError(message)
def sha(p):
 p=Path(p)
 if not p.is_file():return None
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_text())
def pin(row):
 p=Path(row['path']);require(p.is_absolute() and p.resolve()==p and not p.is_symlink(),'Unsafe evidence path');require(sha(p)==row['sha256'],'Pin drift '+str(p));return p
def plan_records():
 p=read(D/'plan.json');F=Path(p['final_root']);require(F.name=='croisement02' and F.parent.name=='final','Unexpected final root');rows=p['records'];require(len(rows)==3 and {Path(r['target']).name for r in rows}==ALLOWED,'Wrong target scope')
 for r in rows:
  t=Path(r['target']);s=Path(r['source']);require(t.parent==F and t.resolve()==t and s.resolve()==s,'Unsafe target/source path');require(sha(s)==r['new_sha256'],'Incoming source drift')
 return p,rows,F
def terminal(events,closure=None):
 require(isinstance(events,list) and events,'Missing admission array');require(events[-1].get('event')=='terminal' and events[-1].get('detail',{}).get('exit_code')==0,'Admission did not succeed');require(not any(e.get('event')=='signal' for e in events),'Interrupted admission');require(any(e.get('event')=='admitted' for e in events),'Not admitted');require(any(e.get('event')=='child-started' for e in events) and any(e.get('event')=='attempt-terminal' for e in events),'No executed child');require(any(e.get('event')=='released' for e in events),'No release');require(all(e.get('detail',{}).get('exit_code')==0 for e in events if e.get('event')=='attempt-terminal'),'Failed child')
 if closure is not None:require(closure.get('server_closed') is True and (closure.get('browser_exit') is None or (type(closure.get('browser_exit')) is int and closure['browser_exit']==0)),'Browser/server not closed')
def gates(path,digest,plan):
 require(path and digest,'Pinned root authority required');require(sha(path)==digest,'Authority hash mismatch');a=read(path);require(a.get('status')=='ROOT_TREE42_FINAL_ENTRYPOINT_INSTALL_APPROVED' and a.get('root_reviewed') is True and a.get('readers_quiescent') is True,'Root review and reader quiescence required');require(a.get('plan_sha256')==sha(D/'plan.json') and a.get('installer_sha256')==sha(__file__),'Authority plan/installer mismatch')
 require(a.get('target_sha256s')=={r['target']:r['new_sha256'] for r in plan['records']},'Authority scope mismatch')
 for kind,expected in [('runtime','TREE42_EIGHT_MISSION_VIEWPORT_CHECKED_PENDING_ROOT_REVIEW'),('palette','TREE42_LIBRARY_SELECTION_PALETTE_SAVE_RELOAD_PASS')]:
  e=a['evidence'][kind];packet=Path(plan['installed_packets'][kind]);require(Path(e['result']['path'])==packet/'browser-v1/result.json' and Path(e['closure']['path'])==packet/'browser-v1/terminal.json' and Path(e['admission']['path'])==packet/'admission.json','Evidence is not exact installed packet')
  for r in e.values():pin(r)
  result=read(e['result']['path']);require(result.get('status')==expected,'Wrong browser result');require(result.get('checks') and all(r.get('pass') is True for r in result['checks']),'Browser checks failed');terminal(read(e['admission']['path']),read(e['closure']['path']))
  review=read(e['review']['path']);require(review.get('status')=={'runtime':'ROOT_INSTALLED_TREE42_EIGHT_MISSION_REVIEW_PASS','palette':'ROOT_INSTALLED_TREE42_LIBRARY_REVIEW_PASS'}[kind] and review.get('visual_review_pass') is True,'Root installed visual review missing')
  for suffix in ['result','admission']:require(review.get('pins',{}).get(e[suffix]['path'])==e[suffix]['sha256'],'Root review missing terminal binding')
  for p,h in review['pins'].items():pin({'path':p,'sha256':h})
  for protected in plan['protected']:
   if '/level-editor/library/' in protected['path']:require(review.get('target_sha256s',{}).get(protected['path'])==protected['sha256'],'Review target binding mismatch '+protected['path'])
  if kind=='runtime':
   require(len(result.get('samples',[]))==456 and len({r['mission'] for r in result['samples']})==8,'Incomplete installed mission coverage')
   require(review.get('checks')==len(result['checks']) and review.get('samples')==456 and review.get('screenshots')==24,'Root mission review coverage mismatch');require(len(review.get('per_mission',{}))==8 and all(r.get('loop_pixels_equal') is True for r in review['per_mission'].values()),'Root loop image review missing')
  else:
   names=[r['name'] for r in result['checks']];require(all(any(s in n for n in names) for s in ['Original Tree42 actual loaded resources','Inserted Tree42 actual loaded resources','Reloaded inserted actual loaded resources']),'Actual loaded mesh/reload guards missing')
 e=a['evidence']['replay'];root=Path(plan['final_replay']);require(Path(e['result']['path'])==root/'result.json' and Path(e['admission']['path'])==root/'admission.json' and Path(e['editable']['path'])==root/'editable.json','Wrong final replay run')
 for r in e.values():pin(r)
 result=read(e['result']['path']);require(result.get('status')=='PASS_FINAL_LOCATION_MOTION_STATIC_EXACT_AND_PACKED_EDITABLE' and result.get('final_root')==plan['final_root'] and result.get('verified_inputs')==75 and result.get('motion_sha256')==MOTION and result.get('static_sha256')==STATIC,'Final replay mismatch');terminal(read(e['admission']['path']));editable=read(e['editable']['path']);require(editable.get('status')=='PASS_FINAL_LOCATION_PACKED_EDITABLE_ALL14_PHASES' and len(editable.get('phases',[]))==14 and editable.get('external_images')==0,'Editable replay incomplete');require(result.get('editable_receipt_sha256')==e['editable']['sha256'],'Editable receipt not bound');require(sha(root/'motion/model.glb')==MOTION and sha(root/'static/model.glb')==STATIC,'Actual final replay model drift')
 return a
def baseline(plan,rows,installed=False):
 for r in rows:require(sha(r['target'])==r['new_sha256' if installed else 'old_sha256'],'Final target drift '+r['target'])
 for r in plan['protected']:pin(r)
def main():
 p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--authority',type=Path);p.add_argument('--authority-sha256');p.add_argument('--run',type=Path);args=p.parse_args();plan,rows,F=plan_records();baseline(plan,rows)
 if not args.apply:
  if args.authority:gates(args.authority,args.authority_sha256,plan)
  print(json.dumps({'status':'ENTRYPOINT_PREFLIGHT_PASS_NO_WRITES','targets':3,'evidence_checked':bool(args.authority)}));return
 gates(args.authority,args.authority_sha256,plan);require(args.run and args.run.is_absolute(),'Fresh absolute journal path required');R=F.parents[3];require(args.run.resolve()==args.run and args.run.is_relative_to(R/'level-editor/work/active/croisement02') and not args.run.exists(),'Unsafe/existing journal directory');require(sha(D/'transaction.py')==plan['transaction_core_sha256'],'Transaction core drift');spec=importlib.util.spec_from_file_location('entrypoint_transaction',D/'transaction.py');core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core);core.PLAN_SHA=sha(D/'plan.json')
 with contextlib.ExitStack() as stack:
  for lock in [R/'level-editor/work/needs-review/lincoln-refinement/render-slots/browser.lock',R/'level-editor/library/.publication.lock']:
   f=stack.enter_context(lock.open('rb'));fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  baseline(plan,rows);authority=gates(args.authority,args.authority_sha256,plan);manifest_sha=sha(F/'retention.json')
  def final_check():baseline(plan,rows,True);require(sha(F/'retention.json')==manifest_sha,'Retention manifest changed during entrypoint transaction')
  journal=core.commit(rows,args.run,final_check,precommit=lambda:(baseline(plan,rows),gates(args.authority,args.authority_sha256,plan)));journal['phase']='THREE_FINAL_ENTRYPOINTS_INSTALLED_DISPATCH_AND_MANIFEST_PENDING';core.durable_json(args.run/'journal.json',journal);core.durable_json(args.run/'authority.json',authority);print('THREE_ENTRYPOINTS_INSTALLED_DISPATCH_AND_MANIFEST_PENDING')
if __name__=='__main__':main()

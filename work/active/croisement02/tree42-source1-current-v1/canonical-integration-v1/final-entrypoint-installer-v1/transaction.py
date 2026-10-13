"""Root-run guarded publication. Default is a read-only dry run; never implicit apply."""
from pathlib import Path
import argparse,contextlib,fcntl,hashlib,json,os,shutil,sys,tempfile,time
def discover_root(start):
 for candidate in (start, *start.parents):
  if (candidate/'AGENTS.md').is_file() and (candidate/'Cargo.toml').is_file() and (candidate/'level-editor').is_dir():return candidate
 raise RuntimeError('Repository root markers missing')
R=discover_root(Path(__file__).resolve().parent);D=Path(__file__).resolve().parent;L=R/'level-editor/library'
PLAN_SHA='7614e22e7b559e7eb1963cbf5fe68662633d87f2f9bec5ba34d938c8c779137c'
def sha(p):
 if not p.exists():return None
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def require(ok,message):
 if not ok:raise RuntimeError(message)
def fsync_dir(p):
 fd=os.open(p,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
def durable_json(p,data):
 fd,tmp=tempfile.mkstemp(prefix='.'+p.name,dir=p.parent)
 try:
  with os.fdopen(fd,'w')as f:json.dump(data,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
  os.replace(tmp,p);fsync_dir(p.parent)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def durable_copy(src,dst):
 require(not dst.exists(),'Copy destination exists: '+str(dst))
 with src.open('rb')as a,dst.open('xb')as b:shutil.copyfileobj(a,b,1024*1024);b.flush();os.fsync(b.fileno())
 shutil.copymode(src,dst);fsync_dir(dst.parent)
def path(value):
 p=Path(value);p=p if p.is_absolute()else R/p
 require(p.resolve().is_relative_to(R),'Path outside workspace: '+str(p))
 require(not p.is_symlink(),'Symlink not allowed: '+str(p));return p
@contextlib.contextmanager
def locked():
 # Same file as promote_staged_publication.library_lock; no lock-file creation.
 with (L/'.publication.lock').open('rb')as f:
  fcntl.flock(f,fcntl.LOCK_EX)
  try:yield
  finally:fcntl.flock(f,fcntl.LOCK_UN)
def verify_pin(pin):
 p=path(pin['path']);require(sha(p)==pin['sha256'],'Pin changed: '+str(p));return p
def evidence(plan):
 pins=[plan['approval'],plan['archer_inventory']]+plan['evidence']
 for pin in pins:verify_pin(pin)
 # Rehash the approved scope, not merely the receipt describing it.
 original=D.parent/'approval-authority.json';frozen=json.loads(original.read_text())
 for n in [19,25]:require(sha(original)==json.loads((D.parent/f'tree-{n}-v1/export.json').read_text())['authority_sha256'],'Original approval authority drift')
 authority=json.loads((D/'execution-authority.json').read_text());rebase=authority['index_rebase'];verify_pin(rebase['supersedes']);verify_pin(rebase['semantic_diff']);verify_pin(rebase['preservation'])
 normalized=json.loads(json.dumps(authority));normalized.pop('index_rebase');normalized['current_index']=frozen['current_index'];normalized['verified_files'][str(L/'3d-assets/index.json')]=frozen['verified_files'][str(L/'3d-assets/index.json')];require(normalized==frozen,'Execution authority changes more than the proven current index pin')
 for p,h in authority['verified_files'].items():require(sha(path(p))==h,'Approved/current authority drift: '+p)
 for n in [19,25]:
  review=json.loads((D.parent/f'tree-{n}-v1/self-review.json').read_text())
  for pin in review['reviewed_images']+review['source_guards']+[review['capture']]:verify_pin(pin)
  capture=json.loads(verify_pin(review['capture']).read_text());base=D.parent/f'tree-{n}-v1/webgl-v1'
  for name,h in capture['images'].items():require(sha(base/name)==h,'Captured image drift: '+name)
 # Stable descriptors across all catalog rows are part of the frozen index proof.
 normal=json.loads((D/'index-normalization-verification.json').read_text());index=json.loads((D/'index.json').read_text());byid={r['id']:r for r in index['assets']}
 for row in normal['asset_guards']:
  require(sha(L/'3d-assets'/byid[row['asset_id']]['descriptor'])==row['descriptor_sha256'],'Descriptor drift: '+row['asset_id'])
def load(verify_sources=True):
 p=D/'publication-plan-final.json';require(sha(p)==PLAN_SHA,'Plan changed');plan=json.loads(p.read_text());require(len(plan['changes'])==16,'Unexpected target count')
 records=[]
 for c in plan['changes']:
  target=path(c['target']);require(target.resolve().is_relative_to((L/'3d-assets').resolve()),'Target outside assets')
  require(target.parent.resolve()==target.parent,'Symlink target parent');source=verify_pin(c['candidate'])if verify_sources else path(c['candidate']['path']);old=c['expected_current'];require(old is None or path(old['path'])==target,'Incorrect old target pin')
  records.append(dict(target=str(target),source=str(source),old_sha256=old['sha256']if old else None,new_sha256=c['candidate']['sha256']))
 require(len({r['target']for r in records})==16,'Duplicate target');records.sort(key=lambda r:r['target']==str(L/'3d-assets/index.json'));require(records[-1]['target']==str(L/'3d-assets/index.json'),'Index must be last');return plan,records
def check_current(records):
 for r in records:require(sha(Path(r['target']))==r['old_sha256'],'Current target drift: '+r['target'])
def check_protected(plan):
 for p in plan['unchanged']:verify_pin(p)
def check_installed(plan,records):
 for r in records:require(sha(Path(r['target']))==r['new_sha256'],'Installed target mismatch: '+r['target'])
 check_protected(plan)
 for asset in ['croisement02-tree-19','croisement02-tree-25','croisement02-terrain']:
  b=L/'3d-assets/croisement02'/asset;lossy=json.loads((b/'lossy.glb.receipt.json').read_text());preview=json.loads((b/'preview.glb.receipt.json').read_text());require(lossy['source']==sha(b/'model.glb')and lossy['output']==sha(b/'lossy.glb'),'Lossy chain mismatch');require(preview['source']==sha(b/'lossy.glb')and preview['output']==sha(b/'preview.glb')and preview['source_model']==f'croisement02/{asset}/lossy.glb','Preview chain mismatch')
def restore(records,folder,journal):
 if journal['phase']=='PREPARING':
  check_current(records);journal['phase']='ROLLED_BACK_NO_REPLACEMENTS';durable_json(folder/'journal.json',journal);return
 for r in records:
  target=Path(r['target']);require(sha(target)in [r['old_sha256'],r['new_sha256']],'Rollback refuses external drift: '+str(target))
  if r['old_sha256']is not None:require(sha(Path(r['backup']))==r['old_sha256'],'Rollback backup corrupt')
 journal['phase']='ROLLING_BACK';durable_json(folder/'journal.json',journal)
 for i,r in enumerate(records):
  target=Path(r['target'])
  if sha(target)==r['old_sha256']:continue
  if r['old_sha256']is None:target.unlink();fsync_dir(target.parent)
  else:
   temp=folder/f'restore-{i}-{time.time_ns()}';durable_copy(Path(r['backup']),temp);temp.chmod(r['old_mode']);os.replace(temp,target);fsync_dir(target.parent)
 check_current(records);journal['phase']='ROLLED_BACK';durable_json(folder/'journal.json',journal)
def commit(records,folder,postcheck,fail_after=None,precommit=lambda:None):
 folder.mkdir(exist_ok=False);require(folder.stat().st_dev==Path(records[0]['target']).parent.stat().st_dev,'Staging must share target filesystem')
 journal=dict(plan_sha256=PLAN_SHA,executor_sha256=sha(Path(__file__)),phase='PREPARING',files=records,installed=[],atomicity='Per-file rename only; lock and quiescent readers required for complete transaction.')
 durable_json(folder/'journal.json',journal)
 for i,r in enumerate(records):
  target=Path(r['target']);require(sha(target)==r['old_sha256'],'Drift before backup');r['old_mode']=target.stat().st_mode&0o777 if target.exists()else None;r['backup']=str(folder/f'{i:02d}.backup')if r['old_sha256']else None;r['incoming']=str(folder/f'{i:02d}.incoming')
  if r['backup']:durable_copy(target,Path(r['backup']));require(sha(Path(r['backup']))==r['old_sha256'],'Backup mismatch');Path(r['backup']).chmod(0o444)
  durable_copy(Path(r['source']),Path(r['incoming']));require(sha(Path(r['incoming']))==r['new_sha256'],'Incoming mismatch')
 journal['phase']='PREPARED';durable_json(folder/'journal.json',journal);precommit();check_current(records)
 try:
  for i,r in enumerate(records):
   require(sha(Path(r['target']))==r['old_sha256'],'Drift immediately before replacement');require(sha(Path(r['incoming']))==r['new_sha256'],'Staged incoming drift');journal['phase']='INSTALLING';journal['next_target']=r['target'];durable_json(folder/'journal.json',journal)
   os.replace(r['incoming'],r['target']);fsync_dir(Path(r['target']).parent);journal['installed'].append(r['target']);durable_json(folder/'journal.json',journal)
   if fail_after is not None and i+1==fail_after:raise RuntimeError('Injected test failure')
  postcheck();journal['phase']='INSTALLED_STATIC_PROOF_PASS_RUNTIME_PROOF_PENDING';journal.pop('next_target',None);durable_json(folder/'journal.json',journal)
 except BaseException:
  restore(records,folder,journal);raise
 return journal
def main():
 parser=argparse.ArgumentParser();mode=parser.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--verify-installed',action='store_true');mode.add_argument('--rollback',type=Path);parser.add_argument('--actor-proof-released',action='store_true');parser.add_argument('--root-reviewed',action='store_true');args=parser.parse_args()
 with locked():
  plan,records=load(verify_sources=not bool(args.rollback))
  if args.rollback:
   folder=args.rollback.resolve();require(folder.parent==D and folder.name.startswith('transaction-'),'Invalid journal directory');j=json.loads((folder/'journal.json').read_text());require(j['plan_sha256']==PLAN_SHA,'Wrong rollback plan');require([(r['target'],r['old_sha256'],r['new_sha256'])for r in j['files']]==[(r['target'],r['old_sha256'],r['new_sha256'])for r in records],'Wrong rollback targets');restore(j['files'],folder,j);print('ROLLED_BACK',folder);return
  if args.verify_installed:check_installed(plan,records);print('PASS installed16 targets, protected files and derivative chains; fresh runtime/browser proof remains required');return
  evidence(plan);check_protected(plan);check_current(records)
  required=sum(Path(r['source']).stat().st_size+(Path(r['target']).stat().st_size if Path(r['target']).exists()else 0)for r in records);require(shutil.disk_usage(D).free>required+2**30,'Insufficient rollback/staging reserve')
  if not args.apply:print(json.dumps(dict(status='DRY_RUN_PASS_NO_CANONICAL_WRITES',plan_sha256=PLAN_SHA,executor_sha256=sha(Path(__file__)),targets=16,index_last=records[-1]['target'],backup_plus_incoming_bytes=required,postinstall='Run --verify-installed and fresh root-owned current browser/runtime proof.')));return
  require(args.actor_proof_released and args.root_reviewed,'Root must explicitly confirm actor proof release and review')
  folder=D/('transaction-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime()));commit(records,folder,lambda:check_installed(plan,records),precommit=lambda:(evidence(plan),check_protected(plan)));print('INSTALLED; runtime/browser proof pending',folder)
if __name__=='__main__':main()

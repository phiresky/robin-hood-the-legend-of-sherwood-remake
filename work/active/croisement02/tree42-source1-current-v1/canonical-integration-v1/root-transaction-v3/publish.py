"""Tree42 guarded publisher. Default preflight is read-only; root authority gates apply."""
from pathlib import Path
import argparse,contextlib,fcntl,hashlib,importlib.util,json,shutil,copy
D=Path(__file__).resolve().parent
R=next(p for p in D.parents if (p/'AGENTS.md').is_file() and (p/'Cargo.toml').is_file())
L=R/'level-editor/library'
CORE=R/'level-editor/work/active/croisement02/shared-publication-core-operational-v1/transaction.py'
CORE_SHA='bd7f16cc69ada60aff2f4bffb16a6f289484a59dc343284603a0c9a153e5092d'
def check(ok,msg):
 if not ok:raise RuntimeError(msg)
def sha(p):
 p=Path(p)
 if not p.exists():return None
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_text())
def safe(p,base=R):
 p=Path(p);check(p.is_absolute() and p.is_relative_to(base) and p.resolve()==p and not p.is_symlink(),'Unsafe path '+str(p));return p
def pins(rows):
 for p,h in rows.items():check(sha(safe(p))==h,'Pin drift '+p)
def core():
 check(sha(CORE)==CORE_SHA,'Shared core drift');s=importlib.util.spec_from_file_location('tree42_shared_transaction',CORE);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def records(plan):
 p=read(safe(plan['proposal']['path']));check(sha(plan['proposal']['path'])==plan['proposal']['sha256'],'Proposal drift')
 rows=[dict(source=x['source'],target=str(L/x['destination']),old_sha256=x['expected_before'],new_sha256=x['sha256'])for x in p['writes']]
 def order(row):
  rel=str(Path(row['target']).relative_to(L))
  if rel=='mission-states/index.json':return 5,rel
  if rel.startswith('scenes/'):return 4,rel
  if rel=='3d-assets/index.json':return 3,rel
  if rel.endswith('.glb'):return 0,rel
  if rel.endswith('.receipt.json'):return 1,rel
  return 2,rel
 rows.sort(key=order)
 check(rows==plan['records'],'Proposal/sorted target scope changed')
 allowed={str(L/'3d-assets/croisement02/croisement02-tree-42'/n)for n in ['model.glb','lossy.glb','asset.json','lossy.glb.receipt.json']}|{str(L/'mission-states/croisement02/reviewed-tree42-motion-v1/contracts'/(n+'.json'))for n in ['Emb05_FoB_MP','Emb07_FoB_JMS','Emb09_FoB_JMS','S03_FoB_MP','Tac02_FoB_EC','Tac06_FoB_EC','Tac19_FoB_EC','Tac21_FoB_EC']}|{str(L/n)for n in ['3d-assets/index.json','mission-states/index.json','scenes/croisement02.rhlos-map.json','mission-states/croisement02/reviewed-tree42-motion-v1/model.glb']}
 check(len(rows)==16 and {r['target']for r in rows}==allowed,'Wrong target scope')
 check(rows[-1]['target']==str(L/'mission-states/index.json'),'Mission index must be last')
 for row in rows:safe(row['source']);safe(row['target'],L)
 return rows
def validate(plan,installed=False):
 check(sha(CORE)==CORE_SHA,'Shared core drift');rows=records(plan);pins(read(plan['proposal']['path'])['proof_pins'])
 for r in rows:
  check(sha(r['source'])==r['new_sha256'],'Source drift '+r['source'])
  check(sha(r['target'])==r['new_sha256' if installed else 'old_sha256'],'Target drift '+r['target'])
 return rows
def authority(path,digest,plan):
 check(path is not None and digest is not None,'Pinned root authority required');safe(path,D.parent);check(sha(path)==digest,'Authority drift');a=read(path)
 check(a.get('root_reviewed') is True and a.get('readers_quiescent') is True and a.get('browser_terminal') is True,'Root review, terminal browsers, quiescent readers required')
 check(a.get('plan_sha256')==sha(D/'plan.json') and a.get('executor_sha256')==sha(__file__),'Authority plan/executor mismatch')
 check(a.get('target_sha256s')=={r['target']:r['new_sha256']for r in plan['records']},'Authority target scope mismatch')
 evidence=a.get('evidence',{});required={'approval_binding','approval_receipt','runtime_review','palette_review','runtime_result','palette_result','runtime_closure','palette_closure','runtime_admission','palette_admission'}
 check(set(evidence)==required,'Exact approval/runtime/palette evidence roles required')
 for e in evidence.values():pins({e['path']:e['sha256']})
 binding=read(evidence['approval_binding']['path']);check(binding.get('status')=='PASS_EXPLICIT_USER_APPROVAL_AND_ALL14_MODEL_PINS','Explicit approval missing');check(binding['approval_sha256']==evidence['approval_receipt']['sha256'],'Approval binding differs');check(str(R/binding['approval_receipt'])==evidence['approval_receipt']['path'],'Approval receipt path differs')
 for kind in ['runtime','palette']:
  review=read(evidence[kind+'_review']['path']);check(review.get('status')=='ROOT_TREE42_'+kind.upper()+'_REVIEW_PASS','Root '+kind+' review missing')
  check(review.get('proposal_sha256')==plan['proposal']['sha256'],'Review proposal differs');check(review.get('target_sha256s')==a['target_sha256s'],'Review target scope differs');check(review.get('visual_review_pass') is True,'Visual review missing')
  rp=review.get('pins',{});pins(rp)
  for suffix in ['result','closure','admission']:
   e=evidence[kind+'_'+suffix];check(rp.get(e['path'])==e['sha256'],'Root review omits exact terminal '+suffix)
  browser_gate(kind,evidence,review,plan)
  gates=review.get('verified_checks',{})
  expected=['eight_missions','all14_phases','owner1_only','placement_preserved'] if kind=='runtime' else ['map_load','group_selection','part_selection','palette_insert','save_reload']
  check(set(gates)==set(expected) and all(gates[k] is True for k in expected),'Incomplete '+kind+' gates')
 return a
def terminal_schema(events, terminal):
 check(isinstance(events,list) and events,'Admission must be a JSON array')
 names=[e.get('event') for e in events]
 check(names[-1]=='terminal' and events[-1].get('detail',{}).get('exit_code')==0,'Admission terminal success missing')
 check('signal' not in names,'Interrupted admission is not accepted')
 check('child-started' in names and 'admitted' in names,'No admitted child')
 start=max(i for i,n in enumerate(names)if n=='child-started')
 check(names[start:]==['child-started','attempt-terminal','released','terminal'],'Actual terminal/release sequence missing')
 check(events[start+1].get('detail',{}).get('exit_code')==0,'Child failed')
 check(terminal.get('server_closed') is True and 'browser_exit' in terminal and (terminal['browser_exit'] is None or (type(terminal['browser_exit']) is int and terminal['browser_exit']==0)),'Runner closure failed')
 # A null exit status is normal: the pinned runner terminates owned Chrome with SIGTERM,
 # awaits its close event, awaits Vite close, then writes terminal.json before Node exits.
 return True

def browser_gate(kind,evidence,review,plan):
 packet=safe(Path(evidence[kind+'_admission']['path']).parent);out=packet/'browser-v1'
 check(Path(evidence[kind+'_result']['path'])==out/'result.json','Result is not from this packet')
 check(Path(evidence[kind+'_closure']['path'])==out/'terminal.json','Closure is not from this packet')
 terminal_schema(read(packet/'admission.json'),read(out/'terminal.json'))
 check(not (out/'failure.json').exists(),'Failure receipt exists')
 result=read(out/'result.json');expected={'runtime':'TREE42_EIGHT_MISSION_VIEWPORT_CHECKED_PENDING_ROOT_REVIEW','palette':'TREE42_LIBRARY_SELECTION_PALETTE_SAVE_RELOAD_PASS'}
 check(result.get('status')==expected[kind],'Unexpected browser result')
 check(isinstance(result.get('checks'),list) and result['checks'] and all(x.get('pass') is True for x in result['checks']),'Browser checks incomplete')
 manifest=read(packet/'packet-pins.json');pins({str(packet/name):digest for name,digest in manifest.items()})
 rp=review['pins'];required=[packet/'packet-pins.json',packet/'run.mjs',packet/'admit.py',out/'consumed-pins.json',out/'module-pins.json',out/'dependency-preflight.json']
 for path in required:check(rp.get(str(path))==sha(path),'Root review missing closure evidence '+str(path))
 consumed=read(out/'consumed-pins.json');check(isinstance(consumed,dict) and consumed,'No consumed resource closure');pins(consumed)
 modules=read(out/'module-pins.json');check(isinstance(modules,dict) and 'level-editor/app/src/Editor3D.tsx' in modules,'Actual Editor3D module closure missing')
 runtime=read(packet/'root-input/runtime.json');pins({str(Path(runtime['root'])/name):digest for name,digest in modules.items()})
 dependency=read(out/'dependency-preflight.json');check(dependency.get('default_export_shapes')==['function','function','function'],'Dependency preflight missing');pins(dependency['pins'])
 catalog=next(r for r in plan['records']if r['target'].endswith('/3d-assets/index.json'));check(consumed.get(catalog['source'])==catalog['new_sha256'],'Browser did not consume exact publication catalog')
 if kind=='runtime':
  cfg=read(packet/'config.json');missions={row['mission'] for row in cfg['missions']};samples=result.get('samples',[]);check(len(missions)==8 and len(samples)==456,'Eight mission sample closure missing')
  check({(s['mission'],s['tick'],s['phase'])for s in samples}=={(m,t,(t%56)//4)for m in missions for t in range(57)},'Missing or wrong phase samples')
  for m in missions:
   for tick in [0,28,56]:
    image=out/f'tree42-{m}-original-{tick}.png';check(rp.get(str(image))==sha(image) and sha(image) is not None,'Root did not pin actual mission capture')
  model=next(r for r in plan['records']if r['target'].endswith('/reviewed-tree42-motion-v1/model.glb'));check(consumed.get(model['source'])==model['new_sha256'],'Animated candidate not consumed')
 else:
  for name in ['library-inserted.png','library-reloaded.png','phase1-result.json']:
   path=out/name;check(rp.get(str(path))==sha(path) and sha(path) is not None,'Root did not pin library save/reload evidence')
 return True

@contextlib.contextmanager
def locked():
 handles=[]
 try:
  for p in [R/'level-editor/work/needs-review/lincoln-refinement/render-slots/browser.lock',L/'.publication.lock']:
   f=safe(p).open('rb');handles.append(f);fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  yield
 finally:
  for f in reversed(handles):fcntl.flock(f,fcntl.LOCK_UN);f.close()
def run(args):
 plan=read(D/'plan.json');digest=sha(D/'plan.json');rows=records(plan)
 if not(args.apply or args.rollback):
  validate(plan,args.verify_installed);print(json.dumps(dict(status='INSTALLED_HASH_CHECK_PASS_RUNTIME_PROOF_PENDING' if args.verify_installed else 'PREFLIGHT_PASS_NO_WRITES',targets=len(rows),authority_required_for_apply=True)));return
 authority(args.authority,args.authority_sha256,plan);check(args.run is not None,'Fresh owned run required');folder=safe(args.run,D);check(folder.parent==D,'Run must be direct child');c=core();c.PLAN_SHA=digest
 with locked():
  if args.rollback:
   j=read(folder/'journal.json');check(j['plan_sha256']==digest,'Journal plan drift');check([(x['target'],x['old_sha256'],x['new_sha256'])for x in j['files']]==[(x['target'],x['old_sha256'],x['new_sha256'])for x in rows],'Journal scope drift')
   for x in j['files']:check(safe(x['backup'],D).parent==folder,'Backup outside run')
   c.restore(j['files'],folder,j);return
  validate(plan);check(not folder.exists(),'Run already exists');reserve=sum(Path(r['source']).stat().st_size+Path(r['target']).stat().st_size for r in rows);check(shutil.disk_usage(D).free>reserve+2**30,'Insufficient backup reserve')
  def pre():
   check(sha(D/'plan.json')==digest,'Plan drift');authority(args.authority,args.authority_sha256,plan);validate(plan)
  original_copy=c.durable_copy;source_pins={r['source']:r['new_sha256']for r in rows}
  def guarded_copy(source,destination):
   if str(source) in source_pins:check(sha(source)==source_pins[str(source)],'Source drift immediately before copy')
   return original_copy(source,destination)
  c.durable_copy=guarded_copy
  c.commit(copy.deepcopy(rows),folder,lambda:validate(plan,True),precommit=pre)
  c.durable_json(folder/'authority.json',read(args.authority));print('INSTALLED_FRESH_CANONICAL_RUNTIME_VERIFICATION_PENDING')
if __name__=='__main__':
 p=argparse.ArgumentParser();mode=p.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--rollback',action='store_true');mode.add_argument('--verify-installed',action='store_true');p.add_argument('--authority',type=Path);p.add_argument('--authority-sha256');p.add_argument('--run',type=Path);run(p.parse_args())

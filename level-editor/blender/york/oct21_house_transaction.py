"""Root-only guarded three-house and additive-retention transaction; default is dry run."""
from pathlib import Path
import argparse,ast,hashlib,importlib.util,json,shutil,subprocess,sys
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1';O=B/'root-transaction-oct21-v1'
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()if Path(p).exists()else None
def protocol(lib):
 p=B/'root-publication-core-transfer-oct21-v1/transaction.py';assert sha(p)=='1b79d5020ec58855514800d8d48b6196eefefedb19ea2ac0937245d8e609787f';spec=importlib.util.spec_from_file_location('retained_publication_core',p);core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core);core.L=lib;core.R=lib.parents[1]
 source=R/'level-editor/blender/york/restart44_static_transaction.py';tree=ast.parse(source.read_text());selected=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in ['verify','commit']];assert len(selected)==2
 ns={'Path':Path,'core':core,'require':core.require,'sha':core.sha,'dump':core.durable_json,'os':__import__('os')};exec(compile(ast.Module(body=selected,type_ignores=[]),str(source),'exec'),ns);return core,ns['commit']
def main():
 a=argparse.ArgumentParser();a.add_argument('--apply',action='store_true');a.add_argument('--root-reviewed',action='store_true');a.add_argument('--readers-quiescent',action='store_true');args=a.parse_args();pins=json.loads((O/'executor-pins.json').read_text())
 for p,h in pins.items():assert sha(p)==h,p
 plan=json.loads((O/'plan.json').read_text());lib=Path(plan['library']);core,commit=protocol(lib);rows=plan['records'];ids=set(plan['asset_ids']);assert len(ids)==3 and len(rows)==91 and plan['retained_new_files']==70
 def verify(before=True):
  for p,h in pins.items():assert sha(p)==h,p
  for p in plan['proofs']+[plan['upstream_plan'],plan['retention_prior']]:assert sha(p['path'])==p['sha256'],p['path']
  for r in rows:
   target=Path(r['target']);assert not target.is_symlink();assert target.parent.resolve()==target.parent
   allowed=(target==lib/'scenes/york.rhlos-map.json'or target==lib/'3d-assets/index.json'or target==Path(plan['final_manifest'])or target.is_relative_to(Path(plan['final_bundle']))or any(target.parent==lib/'3d-assets/york'/aid for aid in ids));assert allowed,target
   assert sha(target)==r['old_sha256'if before else 'new_sha256'],target
   if r['source']:assert sha(r['source'])==r['new_sha256']
  assert rows[-1]['target']==str(lib/'3d-assets/index.json')
 def resources():
  reserve=sum((Path(r['source']).stat().st_size if r['source']else 0)+(Path(r['target']).stat().st_size if Path(r['target']).exists()else 0)for r in rows);free=shutil.disk_usage(lib).free;return {'free_bytes':free,'transaction_backup_and_incoming_bytes':reserve,'required_free_bytes':reserve+10*1024**3,'preserves_10GiB':free>=reserve+10*1024**3}
 with core.locked():
  verify();budget=resources();result={'status':'DRY_RUN_PASS'if budget['preserves_10GiB']else 'RESOURCE_GUARD_REFUSED','asset_ids':sorted(ids),'records':len(rows),'retained_prior_assets_preserved':plan['retained_prior_assets'],'prior_file_records_preserved':plan['retained_prior_file_records'],'plan_sha256':sha(O/'plan.json'),'resources':budget,'canonical_writes':False};core.durable_json(O/'dry-run.json',result);print(json.dumps(result),flush=True)
  if not args.apply:return 0 if budget['preserves_10GiB']else 2
  assert args.root_reviewed and args.readers_quiescent,'Root review and quiescent readers required';assert budget['preserves_10GiB'],budget
  for r in rows:Path(r['target']).parent.mkdir(parents=True,exist_ok=True)
  def precommit():verify()
  def postcheck():
   verify(False);sys.path.insert(0,str(R/'level-editor/refinement'));from asset_index import validate_asset_index
   validate_asset_index(lib/'3d-assets',json.loads((lib/'3d-assets/index.json').read_text()));subprocess.run(['node',str(lib.parent/'blender/york/restart43_validate_static_stage.mjs'),str(lib/'scenes/york.rhlos-map.json'),str(lib),str(O/'installed-strict-loader.json')],cwd=lib.parents[1],check=True)
  commit(rows,O/'transaction',sha(O/'plan.json'),precommit,postcheck);core.durable_json(O/'installed.json',{'status':'INSTALLED_THREE_STATIC_HOUSES_WITH_RETENTION','plan_sha256':sha(O/'plan.json'),'asset_ids':sorted(ids),'retention_manifest_sha256':sha(Path(plan['final_manifest'])),'whole_map_complete':False});print('INSTALLED')
if __name__=='__main__':sys.exit(main())

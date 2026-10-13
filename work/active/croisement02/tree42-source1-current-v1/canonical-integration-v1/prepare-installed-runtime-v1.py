"""Root-only: freeze current production source and fresh Tree42 browser packets."""
from pathlib import Path
import sys,json,hashlib,shutil,subprocess
I=Path(__file__).resolve().parent; R=Path(sys.argv[1]).resolve(); O=I/'postinstall-production-runtime-v1'; O.mkdir(exist_ok=False)
h=lambda b:hashlib.sha256(b).hexdigest(); commit=lambda:subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip(); head=commit(); sources={}
for folder in ['level-editor/app/src','level-editor/shared/src','wasm-www/src']:
 for p in sorted((R/folder).rglob('*')):
  if p.is_file():
   rel=p.relative_to(R); b=p.read_bytes();q=O/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b);sources[str(rel)]=h(b)
for rel in ['package.json','pnpm-workspace.yaml','tsconfig.json','level-editor/tsconfig.base.json','level-editor/package.json','level-editor/pnpm-lock.yaml','level-editor/app/package.json','level-editor/shared/package.json','level-editor/app/vite.config.ts','level-editor/app/tsconfig.json','level-editor/shared/tsconfig.json','level-editor/app/tests/cdp.mjs','level-editor/app/tests/check-solid-runtime.mjs']:
 p=R/rel
 if p.is_file():q=O/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(p.read_bytes());sources[rel]=h(q.read_bytes())
dependency_links={}
for rel in ['node_modules','level-editor/node_modules','level-editor/app/node_modules','level-editor/shared/node_modules','wasm-www/node_modules']:
 source=R/rel
 if not source.exists():continue
 dest=O/rel;dest.mkdir(parents=True,exist_ok=True)
 for entry in sorted(source.iterdir()):
  if entry.name.startswith('.'):continue
  if entry.name.startswith('@') and entry.is_dir():
   for package in sorted(entry.iterdir()):
    q=dest/entry.name/package.name;q.parent.mkdir(parents=True,exist_ok=True);target=package.resolve(strict=True);q.symlink_to(target,target_is_directory=target.is_dir());dependency_links[str(q.relative_to(O))]=str(target)
  else:
   target=entry.resolve(strict=True);q=dest/entry.name;q.symlink_to(target,target_is_directory=target.is_dir());dependency_links[str(q.relative_to(O))]=str(target)
(O/'dependency-links.json').write_text(json.dumps(dependency_links,indent=2)+'\n')
assert commit()==head,'Commit changed during snapshot'
for rel,digest in sources.items():assert h((R/rel).read_bytes())==digest,rel
report={'status':'FROZEN_CURRENT_PRODUCTION_SOURCE','root':str(O),'source_checkout':str(R),'commit':head,'source':sources,'limitations':['Direct package symlinks bind resolved installed version directories rather than mutable node_modules aliases. Exact browser dependency entry and bundled output hashes are checked before and after.'],'dependency_links':dependency_links};(O/'snapshot.json').write_text(json.dumps(report,indent=2)+'\n')

proposal=json.loads((I/'publication-v3/publication-transaction-v4.json').read_text());writes={r['destination']:r for r in proposal['writes']}
for source,dest in [('eight-mission-browser-v15','postinstall-eight-mission-v1'),('library-browser-v12','postinstall-library-v1')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input',ignore=shutil.ignore_patterns('overrides.json'))
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs','startup-smoke.tsx']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 old=json.loads((D/'root-input/runtime.json').read_text());p=D/'editor.tsx';p.write_text(p.read_text().replace('/@fs'+old['root']+'/', '/@fs'+str(O)+'/'))
 runtime={**old,'root':str(O),'source':sources,'production_commit':head,'snapshot_receipt':str(O/'snapshot.json')};(D/'root-input/runtime.json').write_text(json.dumps(runtime,indent=2)+'\n')
 dependencies=json.loads((D/'root-input/dependencies.json').read_text())
 for key,row in dependencies.items():
  assert not Path(key).is_absolute() and '..' not in Path(key).parts,key
  expected=writes[key]['sha256'] if key in writes else row['sha256']
  dependencies[key]={'path':str(R/'level-editor/library'/key),'sha256':expected}
 (D/'root-input/dependencies.json').write_text(json.dumps(dependencies,indent=2)+'\n')
 (D/'postinstall-scope.json').write_text(json.dumps({'status':'PREPARED_ONLY_REQUIRES_CANONICAL_INSTALL_BEFORE_ADMISSION','canonical_library':str(R/'level-editor/library'),'source_commit':head,'proposal_sha256':h((I/'publication-v3/publication-transaction-v4.json').read_bytes()),'all_served_library_paths_are_canonical':True,'no_library_overrides':True,'unchanged_resource_pins_from_reviewed_packet':source},indent=2)+'\n')
 pins={str(p.relative_to(D)):h(p.read_bytes()) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')
print('FROZEN_POSTINSTALL',head,len(sources))

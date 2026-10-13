"""Root-only: freeze current production source and fresh Tree42 browser packets."""
from pathlib import Path
import sys,json,hashlib,shutil,subprocess
I=Path(__file__).resolve().parent; R=Path(sys.argv[1]).resolve(); O=I/'production-runtime-snapshot-v4'; O.mkdir(exist_ok=False)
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
for source,dest in [('eight-mission-browser-v13','eight-mission-browser-v14'),('library-browser-v10','library-browser-v11')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 old=json.loads((D/'root-input/runtime.json').read_text());(D/'editor.tsx').write_text((D/'editor.tsx').read_text().replace('/@fs'+old['root']+'/', '/@fs'+str(O)+'/'))
 runtime={**old,'root':str(O),'source':sources,'production_commit':head,'snapshot_receipt':str(O/'snapshot.json')};(D/'root-input/runtime.json').write_text(json.dumps(runtime,indent=2)+'\n')
 shutil.copyfile(S/'preflight.mjs',D/'preflight.mjs')
 shutil.copyfile(I/'browser-dependencies-v3.mjs',D/'browser-dependencies.mjs')
 dependencies=json.loads((D/'root-input/dependencies.json').read_text());catalog=I/'browser-full-catalog-v2/index.json';dependencies['3d-assets/index.json']={'path':str(catalog),'sha256':h(catalog.read_bytes())};(D/'root-input/dependencies.json').write_text(json.dumps(dependencies,indent=2)+'\n')
 pins={str(p.relative_to(D)):h(p.read_bytes()) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')
print('FROZEN',head,len(sources))

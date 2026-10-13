"""Root-only: freeze current production source and fresh Tree42 browser packets."""
from pathlib import Path
import sys,json,hashlib,shutil,subprocess
I=Path(__file__).resolve().parent; R=Path(sys.argv[1]).resolve(); O=I/'production-runtime-snapshot-v2'; O.mkdir(exist_ok=False)
h=lambda b:hashlib.sha256(b).hexdigest(); commit=lambda:subprocess.check_output(['git','rev-parse','HEAD'],cwd=R,text=True).strip(); head=commit(); sources={}
for folder in ['level-editor/app/src','level-editor/shared/src','wasm-www/src']:
 for p in sorted((R/folder).rglob('*')):
  if p.is_file():
   rel=p.relative_to(R); b=p.read_bytes();q=O/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b);sources[str(rel)]=h(b)
for rel in ['package.json','pnpm-workspace.yaml','tsconfig.json','level-editor/tsconfig.base.json','level-editor/app/package.json','level-editor/shared/package.json','level-editor/app/vite.config.ts','level-editor/app/tsconfig.json','level-editor/shared/tsconfig.json','level-editor/app/tests/cdp.mjs']:
 p=R/rel
 if p.is_file():q=O/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(p.read_bytes());sources[rel]=h(q.read_bytes())
for rel in ['node_modules','level-editor/app/node_modules','level-editor/shared/node_modules','wasm-www/node_modules']:
 p=R/rel
 if p.exists():q=O/rel;q.parent.mkdir(parents=True,exist_ok=True);q.symlink_to(p,target_is_directory=True)
assert commit()==head,'Commit changed during snapshot'
for rel,digest in sources.items():assert h((R/rel).read_bytes())==digest,rel
report={'status':'FROZEN_CURRENT_PRODUCTION_SOURCE','root':str(O),'source_checkout':str(R),'commit':head,'source':sources,'limitations':['Dependency directories remain shared; exact browser dependency entry and bundled output hashes are checked before and after.']};(O/'snapshot.json').write_text(json.dumps(report,indent=2)+'\n')
for source,dest in [('eight-mission-browser-v6','eight-mission-browser-v7'),('library-browser-v3','library-browser-v4')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 old=json.loads((D/'root-input/runtime.json').read_text());(D/'editor.tsx').write_text((D/'editor.tsx').read_text().replace('/@fs'+old['root']+'/', '/@fs'+str(O)+'/'))
 runtime={**old,'root':str(O),'source':sources,'production_commit':head,'snapshot_receipt':str(O/'snapshot.json')};(D/'root-input/runtime.json').write_text(json.dumps(runtime,indent=2)+'\n')
 shutil.copyfile(I/'preflight-full-editor-v1.mjs',D/'preflight.mjs')
 pins={str(p.relative_to(D)):h(p.read_bytes()) for p in D.rglob('*') if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')
print('FROZEN',head,len(sources))

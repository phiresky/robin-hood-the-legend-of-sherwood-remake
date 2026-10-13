from pathlib import Path
import json,hashlib,shutil
I=Path(__file__).resolve().parent;O=I/'browser-full-catalog-v1';O.mkdir(exist_ok=False);plan=json.loads((I/'publication-v3/publication-transaction-v1.json').read_text());row=next(r for r in plan['writes']if r['destination']=='3d-assets/index.json');P=Path(row['source']);h=lambda b:hashlib.sha256(b).hexdigest();original=P.read_bytes();assert h(original)==row['sha256'];catalog=json.loads(original);original_size=len(original);del original
raw=json.dumps(catalog,separators=(',',':')).encode();assert len(raw)<450_000_000,('Too large',len(raw));assert json.loads(raw)==catalog;Q=O/'index.json';Q.write_bytes(raw);pin={'path':str(Q),'sha256':h(raw)};r={'status':'PASS_FULL_CATALOG_EXACT_PARSED_EQUALITY_COMPACT_BYTES','source':row,'original_bytes':original_size,'compact_bytes':len(raw),'asset_count':len(catalog['assets']),'output':pin};(O/'verification.json').write_text(json.dumps(r,indent=2)+'\n')
for source,dest in [('eight-mission-browser-v9','eight-mission-browser-v11'),('library-browser-v6','library-browser-v8')]:
 S=I/source;D=I/dest;D.mkdir(exist_ok=False);shutil.copytree(S/'root-input',D/'root-input')
 for name in ['editor.tsx','admit.py','shared_admission.py','config.json','check.js','run.mjs','browser-dependencies.mjs','reload-check.js','preflight.mjs']:
  p=S/name
  if p.is_file():shutil.copyfile(p,D/name)
 d=json.loads((D/'root-input/dependencies.json').read_text());d['3d-assets/index.json']=pin;(D/'root-input/dependencies.json').write_text(json.dumps(d,indent=2)+'\n')
 pins={str(p.relative_to(D)):h(p.read_bytes())for p in D.rglob('*')if p.is_file()};(D/'packet-pins.json').write_text(json.dumps(pins,indent=2)+'\n');print(D/'admit.py')
row['source']=str(Q);row['sha256']=pin['sha256'];plan['status']='PREPARED_FULL_COMPACT_CATALOG_PENDING_ROOT_CURRENT_BEFORE_GUARD_AND_BROWSER_PASS';plan['catalog_transport_receipt']=str(O/'verification.json');(I/'publication-v3/publication-transaction-v2.json').write_text(json.dumps(plan,indent=2)+'\n');print(r['status'],r['compact_bytes'],r['asset_count'])

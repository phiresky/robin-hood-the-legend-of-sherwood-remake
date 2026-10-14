"""Read-only catalog comparison; never silently refresh a dependency pin."""
from pathlib import Path
import json,hashlib,importlib.util
L=Path(__file__).resolve().parent.parent
I=L.parent/'tree42-source1-current-v1/canonical-integration-v1'
spec=importlib.util.spec_from_file_location('scope',I/'scoped-catalog-rebase-v1.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
oldpath=L/'root-input/catalog-current-v3/index.json';newpath=L/'root-input/catalog-current-v4/index.json'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
expected=json.loads((L/'browser-packet-v3/root-input/dependencies.json').read_text())['3d-assets/index.json']['sha256']
assert sha(oldpath)==expected,'Historical catalog does not match V2 pin'
old=json.loads(oldpath.read_bytes());new=json.loads(newpath.read_bytes())
deps=json.loads((L/'browser-packet-v3/root-input/dependencies.json').read_text());docs=[json.loads((L/'root-input/current-scene.json').read_text())]
scope=m.protected_ids(old,docs,deps)
a=m.rows(old);b=m.rows(new);changed=sorted(k for k in a.keys()|b.keys() if a.get(k)!=b.get(k));protected_changed=[k for k in changed if k in scope or k.startswith('croisement02-')]
headers_same={k:v for k,v in old.items() if k!='assets'}=={k:v for k,v in new.items() if k!='assets'}
report={'status':'PASS_SCOPE_UNCHANGED' if not protected_changed and headers_same else 'REQUIRES_SCOPED_CHANGE_REVIEW','old_sha256':sha(oldpath),'current_sha256':sha(newpath),'current_bytes':newpath.stat().st_size,'headers_unchanged':headers_same,'protected_ids':sorted(scope),'protected_changed_ids':protected_changed,'changed_ids':changed,'changed_row_hashes':{k:{'old':m.digest(a[k]) if k in a else None,'current':m.digest(b[k]) if k in b else None} for k in changed},'canonical_writes':False}
(L/'root-input/catalog-current-v4/comparison.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k not in ['protected_ids','changed_row_hashes']}))

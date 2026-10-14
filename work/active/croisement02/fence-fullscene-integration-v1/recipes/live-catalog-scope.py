"""Read-only scoped gate. Unrelated current rows are never replaced by snapshot rows."""
from pathlib import Path
import hashlib,json,sys
P=Path(__file__).resolve().parent
policy=json.loads((P/'catalog-scope-policy.json').read_text());source=Path(policy['canonical_path'])
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def strings(v):
 if isinstance(v,str):yield v
 elif isinstance(v,dict):
  for x in v.values():yield from strings(x)
 elif isinstance(v,list):
  for x in v:yield from strings(x)
with source.open('rb') as f:raw=f.read()
h=hashlib.sha256(raw).hexdigest();catalog=json.loads(raw);del raw
assert digest({k:v for k,v in catalog.items() if k!='assets'})==policy['headers_sha256'],'Catalog headers changed'
seen=set();order=[]
for row in catalog['assets']:
 key=row['id'];assert key not in seen,'Duplicate catalog id '+key;seen.add(key)
 if key in policy['protected_rows']:
  assert digest(row)==policy['protected_rows'][key],'Protected catalog row changed '+key;order.append(key)
 else:assert not (key.startswith('croisement02-') or any('/croisement02/' in s for s in strings(row))),'New scoped row '+key
assert order==policy['protected_order'],'Protected catalog membership/order changed'
report={'status':'PASS_LIVE_SCOPED_CATALOG_EQUIVALENCE','canonical_sha256':h,'candidate_snapshot_sha256':policy['candidate_snapshot_sha256'],'protected_count':len(order),'unrelated_current_rows_preserved':True,'canonical_writes':False,'proof_scope':'Candidate snapshot only; this does not establish installed runtime proof.'}
if len(sys.argv)>1:Path(sys.argv[1]).write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report),flush=True)

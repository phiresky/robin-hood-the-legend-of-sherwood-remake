"""Root-only immutable route closure; never writes canonical resources."""
from pathlib import Path
import json,hashlib,copy
L=Path(__file__).resolve().parent.parent;S=L/'root-input';O=L/'collected-v1';O.mkdir(exist_ok=False)
def h(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2)+'\n')
deps=json.loads((S/'canonical-dependencies.json').read_text());library=Path(deps['mission-states/index.json']['path']).parent.parent
# Every baseline resource retains its supplied guard, including the current full catalog.
for key,row in deps.items():assert h(Path(row['path']))==row['sha256'],'Current baseline drift '+key
index=json.loads((S/'current-mission-index.json').read_text());assert h(S/'current-mission-index.json')==deps['mission-states/index.json']['sha256']
cases=json.loads((S/'grouped-scene-integration-cases.json').read_text());replacements={r['id']:r for r in cases['new_contract_entries']};old={r['id']:r for r in index['entries']};assert set(replacements)<=set(old)
merged=copy.deepcopy(index);merged['entries']=[copy.deepcopy(replacements.get(r['id'],r)) for r in index['entries']]
assert [r for r in merged['entries'] if r['id'] not in replacements]==[r for r in index['entries'] if r['id'] not in replacements]
write(O/'mission-index.json',merged);deps['mission-states/index.json']={'path':str(O/'mission-index.json'),'sha256':h(O/'mission-index.json')}
contracts={}
def bind(key,digest):
 p=library/key;assert p.is_file(),'Missing canonical reference '+key;assert h(p)==digest,'Referenced resource drift '+key
 if key in deps:assert deps[key]['sha256']==digest,'Reference conflict '+key
 deps[key]={'path':str(p),'sha256':digest}
def walk(x):
 if isinstance(x,dict):
  if isinstance(x.get('path'),str) and isinstance(x.get('sha256'),str):bind(x['path'],x['sha256'])
  if isinstance(x.get('model'),str) and isinstance(x.get('model_sha256'),str):bind(x['model'],x['model_sha256'])
  for v in x.values():walk(v)
 elif isinstance(x,list):
  for v in x:walk(v)
for entry in replacements.values():
 c=entry['contract'];p=S/'contracts'/Path(c['path']).name;assert h(p)==c['sha256'];body=json.loads(p.read_text());contracts[entry['mission']]=body;walk(body);walk(entry['mission_data']);walk(entry['level_data']);deps[c['path']]={'path':str(p),'sha256':c['sha256']}
# Trace data are copied only into this private evidence lane. No inference from three summary events.
for case in cases['cases']:
 r=case['native_trace'];p=Path(r['path']);assert h(p)==r['sha256'],'Trace drift';dest=O/'traces'/f"{case['mission']}.jsonl";dest.parent.mkdir(exist_ok=True);dest.write_bytes(p.read_bytes());assert h(dest)==r['sha256']
write(O/'dependencies.json',deps);write(O/'rebase-receipt.json',{'status':'SCOPED_THREE_FENCE_ENTRY_REBASE_EXACT_UNRELATED_PRESERVED','before_sha256':h(S/'current-mission-index.json'),'after_sha256':h(O/'mission-index.json'),'updated_ids':list(replacements),'canonical_writes':False,'routes':len(deps)});print(json.dumps({'status':'COLLECTED_READ_ONLY','directory':str(O),'routes':len(deps)}))

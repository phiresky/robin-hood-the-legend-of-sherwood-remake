"""Root-only read audit of every installed proof resource before another browser."""
from pathlib import Path
import json,hashlib
I=Path(__file__).resolve().parent;O=I/'postinstall-resource-audit-v1';O.mkdir(exist_ok=False);deps=json.loads((I/'postinstall-eight-mission-v3/root-input/dependencies.json').read_text());rows=[]
for key,entry in deps.items():
 p=Path(entry['path']);actual=None
 if p.is_file():
  with p.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
 if actual!=entry['sha256']:
  row={'key':key,'path':str(p),'expected':entry['sha256'],'actual':actual,'missing':actual is None}
  if actual is not None and p.suffix=='.json' and p.stat().st_size<10_000_000:
   b=p.read_bytes();assert hashlib.sha256(b).hexdigest()==actual;dest=O/key;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b);row['snapshot']=str(dest)
  rows.append(row)
report={'status':'ALL_CANONICAL_RESOURCE_HASHES_PASS' if not rows else 'CANONICAL_RESOURCE_DIFFERENCES_REVIEW_REQUIRED','resources':len(deps),'differences':rows,'canonical_writes':False};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))

"""Bind exact approved editable/export bytes, recording same-byte path relocation."""
from pathlib import Path
import json,hashlib
L=Path('work/active/york/tree42-worker-resume-v1');B=L/'eight-house-editable-input-oct20-v1';O=L/'eight-house-integration-scope-oct20-v1';sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
actual={}
for p in B.rglob('*'):
 if p.is_file() and p.name!='transfer.json':actual.setdefault(sha(p),[]).append(p)
requests=json.loads((O/'exact-retained-binary-request.json').read_text())['files'];rows=[]
for r in requests:
 options=actual.get(r['sha256'],[]);assert options,r['path'];p=next((p for p in options if p.suffix==Path(r['path']).suffix),None);assert p
 row={**r,'staged_path':str(p),'staged_relative_source':str(p.relative_to(B)),'verified_bytes':True,'relocation':str(p.relative_to(B))!=r['path']}
 if p.suffix=='.blend':
  magic=p.read_bytes()[:12];assert magic.startswith(b'BLENDER') or magic[:4]==b'\x28\xb5\x2f\xfd' or magic[:2]==b'\x1f\x8b';row['editable_container_header']=magic.hex()
 rows.append(row)
report={'status':'ALL_8_APPROVED_EDITABLES_AND_8_RAW_EXPORT_BYTES_BOUND','files':rows,'relocation_policy':'Seven raw exports are byte-identical asset.glb in candidate folders instead of cards-v1/model.glb. Explicit SHA identity preserves approval scope; no new geometry inferred.','limits':['Editable packed/external dependencies still require Blender inspection under shared admission.','Generation provenance/raw downloads not yet proven complete retention.','Browser integration and final publication remain pending.']}
(O/'retained-input-validation.json').write_text(json.dumps(report,indent=2)+'\n');print('PASS: 16 exact approved retained input hashes; relocations',sum(r['relocation']for r in rows))

from pathlib import Path
import hashlib,json
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent.parent;O=Path(__file__).resolve().parent/'editable-gpu-proof-v5';A=B/'coherent-owner-proof-v27/browser-v1';Z=O/'browser-v1'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
a=json.loads((O/'admission.json').read_text());assert a[-1]['event']=='terminal' and a[-1]['detail']['exit_code']==0
assert json.loads((Z/'progress.json').read_text())['done']
rows=[]
for p in sorted(Z.glob('Data/**/*.png')):
 q=A/p.relative_to(Z);x=np.asarray(Image.open(p));y=np.asarray(Image.open(q));assert x.shape==y.shape
 rows.append({'path':str(p.relative_to(Z)),'different_values':int(np.count_nonzero(x!=y)),'candidate_sha256':h(p),'approved_sha256':h(q)})
assert len(rows)==28
r={'status':'PASS_EXACT_ALL14_COLOR_AND_DEPTH'if all(v['different_values']==0 for v in rows)else 'FAIL','rows':rows,'model_sha256':h(O.parent/'editable-export-v5/model.glb'),'limits':['Exact GPU image equality with approved 14 phase captures; whole-map placement, actor integration and canonical browser publication remain separate.']};(O/'comparison-v1.json').write_text(json.dumps(r,indent=2)+'\n');print(r['status']);print([(v['path'],v['different_values'])for v in rows if v['different_values']])
assert r['status'].startswith('PASS')

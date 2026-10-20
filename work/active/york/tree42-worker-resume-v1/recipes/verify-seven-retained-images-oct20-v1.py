from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
L=Path('work/active/york/tree42-worker-resume-v1');I=L/'seven-selected-image-input-oct20-v1';S=L/'eight-house-integration-scope-oct20-v1';request=json.loads((S/'seven-selected-image-request.json').read_text());h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();root='/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/';metadata=L/'selected-generation-metadata-oct20-v1';rows=[]
for r in request['files']:assert h(I/r['path'])==r['sha256'],r['path']
for b in request['bindings']:
 folder=next(p.parent for p in metadata.rglob('generated-review.json')if p.parent.name==b['asset']);rel=folder.relative_to(metadata);g=json.loads(next(folder.glob('generation-*/generation.json')).read_text());generated=I/g['outputDirectory'].removeprefix(root);source=np.array(Image.open(I/rel/'input.png').convert('RGBA'));mask=np.array(Image.open(I/rel/'mask.png').convert('RGBA'));filled=np.array(Image.open(generated/'generated-preserved.png').convert('RGBA'));raw=np.array(Image.open(generated/'generated-raw.png').convert('RGBA'));assert source.shape==mask.shape==filled.shape==raw.shape
 protected=mask[:,:,3]==255;editable=mask[:,:,3]==0;assert np.all(protected|editable);changes=int(np.any(source!=filled,axis=2)[protected].sum());assert changes==0,(b['asset'],changes);raw_changes=int(np.any(raw!=filled,axis=2)[editable].sum());assert raw_changes==0,(b['asset'],'editable differs raw',raw_changes);rows.append({'asset':b['asset'],'dimensions':list(source.shape[:2][::-1]),'protected_pixels':int(protected.sum()),'editable_pixels':int(editable.sum()),'protected_changes':changes,'editable_diff_from_selected_raw':raw_changes})
(S/'seven-retained-pixel-validation.json').write_text(json.dumps({'status':'PASS_EXACT_SELECTED_IMAGES_AND_LOCAL_PROTECTED_COMPOSITES','files_verified':len(request['files']),'rows':rows},indent=2)+'\n');print('47 exact files, 7 protected composites independently PASS')

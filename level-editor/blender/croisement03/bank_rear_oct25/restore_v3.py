"""Verify the single response and restore protected approved pixels locally."""
from pathlib import Path
import json,hashlib,base64,io
import numpy as np
from PIL import Image
WT=Path(__file__).resolve().parents[4];O=WT/'level-editor/work/active/croisement03/recovery-oct12-v1/bank052-rear-correction-oct25-v3';E=O/'experiment';G=next(E.glob('generation-*'));D=O/'restored';D.mkdir(exist_ok=False)
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest();arr=lambda p:np.array(Image.open(p).convert('RGBA'))
g=json.loads((G/'generation.json').read_text());c=Path(g['cache']);req=json.loads((c/'request.json').read_text());res=json.loads((c/'response.json').read_text());inp=arr(E/'input.png');raw=arr(G/'generated-raw.png');m=arr(E/'mask.png')[:,:,3]==0
assert g['status']==res['status']==200 and g['provider']=='openrouter' and g['model']=='openai/gpt-image-2.5-sunburst';assert not g['maskSent'];assert req['parameters']['size']=='1536x1920';assert raw.shape==inp.shape==(1920,1536,4);assert req['input_sha256']==sha(E/'input.png');assert len(g['auxiliary_references']['references'])==3;assert 'sheet of 20 views' in req['parameters']['prompt'];assert 'eight views' not in req['parameters']['prompt'].lower()
assert np.array_equal(arr(io.BytesIO(base64.b64decode(res['body']['data'][0]['b64_json']))),raw)
out=inp.copy();out[m,:3]=raw[m,:3];out[m,3]=255;assert np.array_equal(out[~m],inp[~m]);assert np.array_equal(out,arr(G/'generated-preserved.png'));Image.fromarray(out).save(D/'generated-restored.png')
navy=m&(abs(out[:,:,:3].astype(int)-[16,32,51]).max(2)<=12);black=m&(out[:,:,:3].max(2)<=15);gray=m&(np.ptp(out[:,:,:3].astype(int),axis=2)<=4)
r={'status':'RESPONSE_AND_LOCAL_RESTORE_VERIFIED_VISUAL_REVIEW_PENDING','size':[1536,1920],'references':3,'protected_changes':0,'editable_pixels':int(m.sum()),'navy_editable':int(navy.sum()),'black_editable':int(black.sum()),'neutral_editable':int(gray.sum()),'raw_changed_protected':int(np.any(raw[~m]!=inp[~m],axis=1).sum()),'files':{str(p):sha(p) for p in [G/'generation.json',G/'generated-raw.png',D/'generated-restored.png',E/'input.png',E/'mask.png',c/'request.json',c/'response.json']},'per_view':[]}
for i in range(20):
 sl=(slice(i//4*384,(i//4+1)*384),slice(i%4*384,(i%4+1)*384));r['per_view'].append({'view':i,'editable':int(m[sl].sum()),'navy':int(navy[sl].sum()),'black':int(black[sl].sum()),'neutral':int(gray[sl].sum())})
(D/'review.json').write_text(json.dumps(r,indent=2)+'\n');print({k:v for k,v in r.items() if k not in ['files','per_view']})

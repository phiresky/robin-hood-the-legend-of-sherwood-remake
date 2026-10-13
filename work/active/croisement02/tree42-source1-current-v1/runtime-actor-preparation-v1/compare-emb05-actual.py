from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent.parent;I=B/'emb05-observed-actor-gpu-proof-v1/browser-v1';E=B/'emb05-independent-pixel-oracle-v1';O=B/'emb05-observed-actor-actual-comparison-v1';assert not O.exists()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
actual=read(I/'qualification-result.json');expected=read(E/'report.json');assert actual['status']=='OBSERVED_EMB05_ACTOR_GPU_CONDITIONAL_PASS_PENDING_ROOT_REVIEW';assert len(actual['cards'])==len(expected['rows'])==114;assert all(c['pass']for c in actual['checks']);pins={str(I/'qualification-result.json'):sha(I/'qualification-result.json'),str(E/'report.json'):sha(E/'report.json')};rows=[]
for a,e in zip(actual['cards'],expected['rows']):
 assert a['tick']==e['tick']and a['phase']==e['phase']and a['probe']==('conditional-outlined'if e['draw_hidden']else'conditional-hidden');ap=I/a['path'];ep=E/e['path'];assert sha(ap)==a['sha256']and sha(ep)==e['png_sha256'];pins[str(ap)]=a['sha256'];pins[str(ep)]=e['png_sha256'];av=np.array(Image.open(ap).convert('RGBA'));ev=np.array(Image.open(ep).convert('RGBA'));assert hashlib.sha256(ev.tobytes()).hexdigest()==e['rgba_sha256'];diff=np.any(av!=ev,axis=2);rows.append({'tick':e['tick'],'source_frame':e['phase'],'draw_hidden':e['draw_hidden'],'rgba_mismatch_pixels':int(diff.sum()),'residuals':[{'xy':[int(x),int(y)],'actual':av[y,x].tolist(),'expected':ev[y,x].tolist()}for y,x in np.argwhere(diff)]})
O.mkdir();report={'status':'PASS_ALL114_ACTUAL_RGBA_MATCH_INDEPENDENT_PACKED_ORACLE'if all(r['rgba_mismatch_pixels']==0 for r in rows)else'FAIL_ACTUAL_INDEPENDENT_PACKED_ORACLE','rows':rows,'pins':pins,'limits':expected['limits']};(O/'comparison.json').write_text(json.dumps(report,indent=2)+'\n');print({'status':report['status'],'cases':len(rows),'mismatch_pixels':sum(r['rgba_mismatch_pixels']for r in rows)})

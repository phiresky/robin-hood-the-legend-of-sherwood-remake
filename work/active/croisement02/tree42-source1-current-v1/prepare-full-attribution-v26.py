from pathlib import Path
import json,hashlib,shutil
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;O=B/'coherent-owner-body-v26';R=O/'native-context';R.mkdir(exist_ok=True);q=json.loads((B/'native-context-transfer-request.json').read_text());contract=Path(q['contract_local']);native=json.loads(contract.read_text())['native'];changed=np.zeros((357,368),bool)
for phase in range(14):
 a=np.array(Image.open(B/f'coherent-owner-body-v25-cpu-audit/phase-{phase:02}-after-cpu.png'));b=np.array(Image.open(B/f'coherent-owner-body-v25-cpu-audit/phase-{phase:02}-before-cpu.png'));n=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));changed|=np.any(a!=b,axis=2)&(n[:,:,3]==0)
refs={native['background']['sha256']:native['background']};entries=[]
for kind,es in [('element',native['elements']),('patch_state',native['patch_states']),('background_state',native.get('background_states',[]))]:
 for e in es:
  if e['id']=='animation1':continue
  groups={'frames':e['frames']}if'frames'in e else{k:e[k]for k in ['initial','transition','final']if k in e};matched=[]
  for group,frames in groups.items():
   for i,r in enumerate(frames):
    x,y=[a+b for a,b in zip(e['display_position'],r['offset'])];lo=[max(0,x-594),max(0,y-659)];hi=[min(368,x+r['width']-594),min(357,y+r['height']-659)]
    if lo[0]>=hi[0]or lo[1]>=hi[1]or not changed[lo[1]:hi[1],lo[0]:hi[0]].any():continue
    refs[r['sha256']]=r;matched.append({'group':group,'frame':i,'map_position':[x,y],'ref':r})
  if matched:entries.append({'kind':kind,'id':e['id'],'frames':matched})
index={p.name:p for p in B.rglob('*.png')if len(p.stem)==64};missing=[];pins=[]
for sha,r in refs.items():
 target=R/Path(r['path']).name;source=index.get(target.name)
 if source:
  assert hashlib.sha256(source.read_bytes()).hexdigest()==sha
  if target!=source:shutil.copyfile(source,target)
  pins.append({'path':str(target.resolve()),'sha256':sha})
 else:missing.append({'path':r['path'],'sha256':sha,'destination':str(target.resolve()),'width':r['width'],'height':r['height']})
(O/'resource-transfer-request.json').write_text(json.dumps(missing,indent=2)+'\n');(O/'native-context-index.json').write_text(json.dumps({'contract':str(contract),'contract_sha256':hashlib.sha256(contract.read_bytes()).hexdigest(),'background':native['background'],'entries':entries,'local_pins':pins,'changed_unique_points':int(changed.sum()),'all_native_bounds_examined':True},indent=2)+'\n');print('References',len(refs),'local',len(pins),'missing',len(missing))

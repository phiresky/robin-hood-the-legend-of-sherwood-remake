"""Measure whether a shared screen translation explains visible motion residuals."""
from pathlib import Path
import json
import numpy as np
from PIL import Image
D=Path('level-editor/work/active/croisement02/log-trap-completion-oct13-v1');O=D/'native-foreground-context-oct20-v2';level=json.loads((D/'root-native-composition-transfer-oct20-v1/Croisement02.rhp.json').read_text());sprite=level['animations'][2]['sprite'];bank=Path('/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/datadirs/fullgame_gog_hackable/Data/Animations/Day/Treecr02.rhs.d');profile=next(p for p in json.loads((bank/'manifest.json').read_text())['profiles'] if p['name']==sprite['profile_name']);row=profile['rows'][0];masks=[]
for f in row['frames']:
 a=np.array(Image.open(bank/profile['name']/row['path']/f['file']).convert('RGBA'));a[np.all(a[:,:,:3]==[0,251,0],axis=2),3]=0;canvas=Image.new('RGBA',(1792,1152));canvas.alpha_composite(Image.fromarray(a),(round(sprite['position_x']+f['offset_x']),round(sprite['position_y']+f['offset_y'])));masks.append(np.array(canvas)[441:678,390:646,3]>0)
weight=1-np.mean(masks,axis=0);wood=np.load(D/'tree30-actual-wood-depth-oct20-v1/depth.npz')['depth'];records=[]
for tick in (0,24,39,66,87):
 data=np.load(D/'eighteen-native-full-tree-source-oct20-v1'/f'depth-{tick:03d}.npz');dep=data['depth'];src=data['source_alpha'];trials=[]
 for dy in range(-15,16):
  for dx in range(-15,16):
   shifted=np.full(dep.shape,-np.inf);ys=slice(max(0,dy),min(237,237+dy));xs=slice(max(0,dx),min(256,256+dx));shifted[ys,xs]=dep[slice(max(0,-dy),min(237,237-dy)),slice(max(0,-dx),min(256,256-dx))];vis=np.isfinite(shifted)&(shifted>wood+1e-5);missing=float((weight*(src&~vis)).sum());extra=float((weight*(vis&~src)).sum());trials.append(dict(dx=dx,dy=dy,missing=missing,extra=extra,loss=missing+extra))
 best=min(trials,key=lambda x:x['loss']);baseline=next(t for t in trials if t['dx']==0 and t['dy']==0);records.append(dict(tick=tick,best=best,baseline=baseline));print(records[-1],flush=True)
(O/'translation-probe.json').write_text(json.dumps({'status':'SCREEN_TRANSLATION_DIAGNOSTIC_ONLY_NO_GEOMETRY_CHANGED','limitations':['Shifted depth is approximate; actual camera-plane translation needs recomputed depth and terrain support.','Endpoints are diagnostic only and remain unchanged in the accepted geometry candidate.','Uses average native foreground visibility across all14 ambient frames.'], 'phases':records},indent=2)+'\n')

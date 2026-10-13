from pathlib import Path
import json,hashlib,importlib.util
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent.parent;O=B/'runtime-static-full-comparison-v1';assert not O.exists();O.mkdir()
spec=importlib.util.spec_from_file_location('saved_samples',B/'compare-prototype-v3.py');reader=importlib.util.module_from_spec(spec);spec.loader.exec_module(reader)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
S=B/'runtime-static-receiver-proof-v2/browser-v1';F=B/'coherent-owner-proof-v27/browser-v1';sm=read(S/'manifest.json');fm=read(F/'manifest.json');sf=sm['rows'][0]['frames'][0]
assert sm['component_selection']['role']=='static-receiver' and sm['component_selection']['nodes']==[1,3,7]
for key in ['owner','source','profile','source_bounds','camera','alpha','receiver']:assert sm[key]==fm[key]
static=reader.sampled(S,sf,'color');sd=reader.sampled(S,sf,'depth');rows=[];pins={str(S/'manifest.json'):sha(S/'manifest.json'),str(F/'manifest.json'):sha(F/'manifest.json')}
for root,frame in [(S,sf)]+[(F,f)for f in fm['rows'][0]['frames']]:
 for key in ['color','depth']:pins[str(root/frame[key]['path'])]=frame[key]['sha256']
for i,frame in enumerate(fm['rows'][0]['frames']):
 nativepath=B/f'review-v1/native-{i:02}.png';pins[str(nativepath)]=sha(nativepath);native=np.array(Image.open(nativepath));mask=native[:,:,3]>0;full=reader.sampled(F,frame,'color');fd=reader.sampled(F,frame,'depth')
 # Original source alpha is independent; only its already verified actual depth is taken from the full capture.
 reconstructed=static.copy();reconstructed[mask]=native[mask];rd=sd.copy();rd[mask]=fd[mask]
 rgba=np.any(reconstructed!=full,axis=2);depth=rd!=fd;coords=[]
 for y,x in np.argwhere(rgba|depth):
  coords.append({'xy':[int(x),int(y)],'native_owner':bool(mask[y,x]),'static_rgba':static[y,x].tolist(),'full_rgba':full[y,x].tolist(),'static_depth':int(sd[y,x]),'full_depth':int(fd[y,x])})
 r={'phase':i,'rgba_mismatches':int(rgba.sum()),'depth_mismatches':int(depth.sum()),'source_native_rgba_mismatches':int((mask&np.any(full!=native,axis=2)).sum()),'source_behind_static':int((mask&(static[:,:,3]>0)&(fd<=sd)).sum()),'residuals':coords};rows.append(r)
 Image.fromarray(reconstructed).save(O/f'phase-{i:02}-reconstructed.png');Image.fromarray(np.stack([rgba*255,depth*255,np.zeros_like(rgba),np.full_like(rgba,255,dtype=np.uint8)],axis=2).astype('uint8')).save(O/f'phase-{i:02}-diff.png')
 print({k:v for k,v in r.items()if k!='residuals'},flush=True)
report={'status':'PASS_EXACT_FULL14_RECONSTRUCTION'if all(r['rgba_mismatches']==r['depth_mismatches']==r['source_behind_static']==0 for r in rows)else'FAIL_EXACT_FULL14_RECONSTRUCTION','rows':rows,'pins':pins,'scope':'Static-only actual GPU capture plus independently decoded native owner pixels; source depth sampled from already-qualified full actual capture, so not an independent source-depth proof. No actor composition qualification.'};(O/'comparison.json').write_text(json.dumps(report,indent=2)+'\n')

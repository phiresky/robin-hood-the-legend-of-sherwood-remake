from pathlib import Path
import json,hashlib
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent.parent;P=B/'emb05-production-pixels-v110';H=B/'emb05-production-policy-v110';O=B/'emb05-production-binding-v2';O.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
pins={}
for directory in [P,H]:
 t=read(directory/'transfer.json')
 for f in t:
  path=directory/f['file'];assert sha(path)==f['sha256'];pins[str(path)]=f['sha256']
m=read(P/'manifest.json');binding=read(B/'emb05-observed-actor-binding-v1/binding.json');rows=[]
for f in m['frames']:
 path=P/f['file'];assert sha(path)==f['sha256'];raw=np.frombuffer(path.read_bytes(),dtype='<u2');r=binding['resources'][binding['bank_bindings'][str(f['bank_id'])]['png_sha256']];p=Path(r['path']);assert sha(p)==r['sha256'];rgba=np.array(Image.open(p).convert('RGBA'));rgb=rgba[:,:,:3].astype(np.uint16);packed=((rgb[:,:,0]>>3)<<11)|((rgb[:,:,1]>>2)<<5)|(rgb[:,:,2]>>3);packed[rgba[:,:,3]==0]=0x7c0;assert np.array_equal(packed.ravel(),raw);assert not np.any(raw==10596);pins[str(p)]=sha(p);rows.append({'bank_id':f['bank_id'],'raw_path':str(path),'raw_sha256':sha(path),'png_sha256':r['sha256'],'pixels':int(raw.size),'mismatched_pixels':0,'literal_ambient_key_collisions':0})
trace=[json.loads(line)for line in(H/'native-v110-emb05-host-policy.jsonl').read_text().splitlines()];assert len(trace)==57
for i,s in enumerate(trace):
 assert s['engine_frame']==i+1;assert s['weather']['ambiance']=='Day'and s['weather']['night_color']==10596;assert s['initial_ambiance']=='Day'and s['initial_night_color']==10596;assert all(r is None for r in s['set_draw_hidden_requests_in_application_order'])
source=read(H/'native-emb05-host-policy-source-v1.json');assert source['current_host_default_draw_hidden'] is True and source['default_global_shadow_percent']==40
report={'status':'PASS50_NATIVE_PIXEL_FRAMES_AND57_DEFAULT_HOST_POLICY_SAMPLES','policy':{'draw_hidden':True,'shadow_key':10596,'shadow_strength_percent':40,'pixel_depth':16,'variant':'Day','dynamic_and_initial_ambiance_equal':True},'frames':rows,'samples':trace,'pins':pins,'scope':'Current default host constructor plus observed startup/script requests and56 updates. No custom preexisting user toggles asserted.','limits':['Tree42/source1 and three actual guards only; full native scene and delivery integration remain separate.','Raw compressed-bank decoder preserved31shadow markers; renderer substitutes actual10596. There are zero literal10596 actor-source pixels, so collision-remap ambiguity is absent.']};(O/'report.json').write_text(json.dumps(report,indent=2)+'\n');print({'status':report['status'],'frames':len(rows),'pixels':sum(r['pixels']for r in rows)})

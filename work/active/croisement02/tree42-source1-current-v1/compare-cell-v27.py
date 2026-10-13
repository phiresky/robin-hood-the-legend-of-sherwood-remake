from pathlib import Path
import json,hashlib,importlib.util
import numpy as np
from PIL import Image
B=Path(__file__).resolve().parent;spec=importlib.util.spec_from_file_location('sampler_comparison',B/'compare-prototype-v3.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def compare():
 oldroot=B/'coherent-owner-proof-v26/browser-v1';newroot=B/'coherent-owner-proof-v27/browser-v1';out=B/'coherent-owner-cell-actual-comparison-v27';assert not out.exists();requests=read(B/'coherent-owner-proof-v27/requests.json');old=read(oldroot/'manifest.json');new=read(newroot/'manifest.json');rows=[]
 for key in ['owner','source','profile','source_bounds','camera','alpha','receiver']:assert old[key]==new[key]
 assert len(old['rows'][0]['frames'])==len(new['rows'][0]['frames'])==14
 for phase,(a,b)in enumerate(zip(old['rows'][0]['frames'],new['rows'][0]['frames'])):
  for key in ['source_delay','source_distance','source_offset','source_sound','render_offset']:assert a[key]==b[key]
  for key in ['clip','clip_time_seconds','placement_sha256']:assert a['provenance'][key]==b['provenance'][key]
  assert b['provenance']['model_sha256']==requests[phase]['model']['sha256']==sha(B/'coherent-owner-body-v27'/requests[phase]['model']['path'])
  before=module.sampled(oldroot,a,'color');after=module.sampled(newroot,b,'color');bd=module.sampled(oldroot,a,'depth');ad=module.sampled(newroot,b,'depth');native=np.array(Image.open(B/f'review-v1/native-{phase:02}.png'));domain=native[:,:,3]>0;change=np.any(before!=after,axis=2);dchange=bd!=ad;row={'phase':phase,'native_source_rgba_mismatches':int((domain&np.any(after!=native,axis=2)).sum()),'outside_source_rgba_changes':int((~domain&change).sum()),'outside_source_depth_changes':int((~domain&dchange).sum()),'source_rgba_changes':int((domain&change).sum()),'source_depth_changes':int((domain&dchange).sum()),'all_rgba_change_coordinates':[[int(x),int(y)]for y,x in np.argwhere(change)]};row['pass']=all(row[k]==0 for k in ['native_source_rgba_mismatches','outside_source_rgba_changes','outside_source_depth_changes']);rows.append(row)
 out.mkdir();result={'status':'PASS_ACTUAL_NATIVE_AND_V26_OUTSIDE_PRESERVATION'if all(r['pass']for r in rows)else'FAIL_ACTUAL_NATIVE_AND_V26_OUTSIDE_PRESERVATION','rows':rows,'limits':['This does not waive the separate original baseline comparison, source/static attribution review, or user geometry/appearance approval.','All actual pixels outside independent moving source alpha must remain exact to V26; source masks are unchanged.']};(out/'comparison.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':compare()

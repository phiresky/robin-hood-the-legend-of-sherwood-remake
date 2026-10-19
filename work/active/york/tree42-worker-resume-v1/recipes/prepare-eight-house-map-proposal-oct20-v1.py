"""Build a private map proposal by changing only the eight approved asset pins."""
from pathlib import Path
import json,hashlib,copy
L=Path('work/active/york/tree42-worker-resume-v1');O=L/'eight-house-integration-scope-oct20-v1';base=L/'canonical-scope-input-oct19-v1/level-editor/library/scenes/york.rhlos-map.json';scope=json.loads((O/'scope.json').read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();assert sha(base)==scope['scene_sha256'];original=json.loads(base.read_text());proposal=copy.deepcopy(original);rows={a['id']:a for a in proposal['assetSources']};patch=[]
for r in scope['assets']:
 row=rows[r['asset_id']];old=copy.deepcopy(row)
 for w in r['writes_after_required_checks']:
  name=Path(w['destination']).name
  if name=='model.glb':row['model_sha256']=w['source_sha256']
  elif name=='asset.json':row['descriptor_sha256']=w['source_sha256']
 assert {k:v for k,v in old.items()if k not in ['model_sha256','descriptor_sha256']}=={k:v for k,v in row.items()if k not in ['model_sha256','descriptor_sha256']};patch.append({'asset_id':r['asset_id'],'before':old,'after':copy.deepcopy(row)})
restored=copy.deepcopy(proposal)
for entry in restored['assetSources']:
 match=next((p for p in patch if p['asset_id']==entry['id']),None)
 if match:entry.clear();entry.update(match['before'])
assert restored==original
out=O/'proposed-york.rhlos-map.json';out.write_text(json.dumps(proposal,indent=2)+'\n');(O/'map-proposal.json').write_text(json.dumps({'status':'PRIVATE_EXACT_EIGHT_ASSET_PIN_PATCH','baseline_sha256':sha(base),'proposed_sha256':sha(out),'patch':patch,'unchanged':'All placements, terrain, market-state assembly/remainder asset references, camera, provenance, and other fields exactly preserved.','publication':False,'browser_launched':False,'limits':'Rebase the same patch against live root scene under guards; this file is not authority to overwrite later unrelated changes.'},indent=2)+'\n');print('Private eight-asset map proposal passed complete outside-field equality')

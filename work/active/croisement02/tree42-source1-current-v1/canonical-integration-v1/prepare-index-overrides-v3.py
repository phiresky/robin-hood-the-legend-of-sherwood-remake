from pathlib import Path
import json,hashlib,copy
I=Path(__file__).resolve().parent;S=I.parent/'canonical-snapshot-v88/library';O=I/'publication-v3';L=O/'library'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2)+'\n')
static='3d-assets/croisement02/croisement02-tree-42/model.glb';desc='3d-assets/croisement02/croisement02-tree-42/asset.json';d=json.loads((L/desc).read_text());rows=[]
i=json.loads((S/'3d-assets/index.json').read_text());old=copy.deepcopy(i);matches=[e for e in i['assets']if e['id']=='croisement02-tree-42'];assert len(matches)==1;e=matches[0];e['descriptor_sha256']=h(L/desc);e['editor']=d
assert all(a==b for a,b in zip(i['assets'],old['assets'])if a['id']!='croisement02-tree-42');save(L/'3d-assets/index.json',i)
i=json.loads((S/'mission-states/index.json').read_text());count=0
for e in i['entries']:
 p=e.get('contract',{}).get('path','')
 if p.startswith('mission-states/croisement02/reviewed-tree42-motion-v1/contracts/'):
  assert (L/p).is_file();e['contract']['sha256']=h(L/p);count+=1
assert count==8;save(L/'mission-states/index.json',i)
i=json.loads((S/'scenes/croisement02.rhlos-map.json').read_text());e=[v for v in i['assetSources']if v.get('id')=='croisement02-tree-42'];assert len(e)==1;e=e[0];e['model_sha256']=h(L/static);e['descriptor_sha256']=h(L/desc);save(L/'scenes/croisement02.rhlos-map.json',i)
for rel in ['3d-assets/index.json','mission-states/index.json','scenes/croisement02.rhlos-map.json']:rows.append({'path':rel,'before_sha256':h(S/rel),'after_sha256':h(L/rel)})
save(O/'index-overrides-v1.json',{'status':'PRIVATE_FROZEN_V88_BASE_REQUIRES_CURRENT_ROOT_GUARD','changes':rows,'scope':['Exactly one Tree42 library index descriptor/embedded descriptor','Eight Tree42 contract hashes','Exactly one Tree42 map assetSources model/descriptor hash'],'scene_placements_changed':False,'lossy_derivative':'Awaiting staged derivation; existing lossy_model path retained only in private stage, never eligible for publication until refreshed receipt verified'})
print('Prepared three private index/map overrides')

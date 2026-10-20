"""Prepare isolated per-frame contracts from pinned mission data; no publication."""
from pathlib import Path
from copy import deepcopy
import json,hashlib
ROOT=Path(__file__).resolve().parents[4];B=ROOT/'level-editor/work/active/croisement02/profile01-current-input-v1';I=B/'current-native-contract-input-oct20-v1';LIB=I/'level-editor/library';OUT=B/'private-discrete-contracts-v36'
def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pin(p):return {'path':str(p),'sha256':sha(p)}
for r in read(I/'transfer.json')['files']:assert sha(I/r['path'])==r['sha256']
assert not list(OUT.glob('**/*.json'));(OUT/'contracts').mkdir(parents=True,exist_ok=True)
prep=read(B/'endpoint-correspondence-v34/physical-binding-preparation.json');motion=pin(B/'endpoint-correspondence-v34/report.json');inputs=read(B/'four-reference-state-inputs-v26/inputs.json')['rows'];rows=[]
for mission,idx,template in [('Emb05_FoB_MP',6,LIB/'mission-states/croisement02/contracts/Emb05_FoB_MP-south-cart.json'),('Tac19_FoB_EC',4,LIB/'mission-states/croisement02/contracts/Tac19_FoB_EC-south-cart.json'),('Tac21_FoB_EC',3,LIB/'mission-states/croisement02/contracts/Tac21_FoB_EC-net-01-empty.json'),('Tac06_FoB_EC',0,B.parent/'archer03-04-discrete-delivery-v3/contracts/archer03-Tac06_FoB_EC.json')]:
 native=deepcopy(read(template)['native']);mission_path=LIB/f'mission-states/croisement02/source/{mission}.rhm.json';raw=read(mission_path)['mission_patches'][idx];assert raw['element_fx']['sprite']['profile_name']=='Croisement02 - hidden archer01'
 patches=native['patch_states'];patch=next(p for p in patches if p['source']['index']==idx);assert patch['profile']['name']=='Croisement02 - hidden archer01';changes=[]
 for p in patches:
  if p is not patch and p.get('activation')!='phases':continue
  activation='phases' if p is patch else 'initial-only'
  if p.get('activation')!=activation:changes.append({'id':p['id'],'before':p.get('activation'),'after':activation});p['activation']=activation
 assert patch['definitive'] and patch['integrate_in_background'] and not patch['final']
 assert len(patch['initial'])==1 and len(patch['transition'])==3
 for sf,nf in zip(inputs,patch['initial']+patch['transition']):
  assert sf['frame']['size']==[nf['width'],nf['height']]
  assert sf['frame']['top_left']==[a+b for a,b in zip(patch['display_position'],nf['offset'])]
  assert sf['frame']['delay']==nf['delay']==1
 physical={'initial':deepcopy(prep['initial']),'applied':deepcopy(prep['applied']),'motion':{'kind':'native-patch-model-frames','patch_id':patch['id'],'source_motion_sha256':motion['sha256'],'model_frames':deepcopy(prep['model_frames'])}}
 for endpoint in [physical['initial'],physical['applied'],*physical['motion']['model_frames']]:
  for binding in endpoint:binding['position']=[0,0,0]
 family={'id':'archer01-'+mission,'element_ids':[],'background_ids':[],'patch_ids':[patch['id']],'body_terminal_tick':5,'physical':physical}
 contract={'version':1,'scope':'controlled-state-preview','native':native,'families':[family]};path=OUT/'contracts'/f'{family["id"]}.json';path.write_text(json.dumps(contract,indent=2)+'\n');rows.append({'mission':mission,'patch_index':idx,'patch_id':patch['id'],'source_contract':pin(template),'activation_changes':changes,'contract':pin(path),'mission_source':{'name':mission,'data':pin(mission_path),'level':pin(LIB/'mission-states/croisement02/source/Croisement02.rhp.json'),'camera':{'kind':'oblique-orthographic','elevation_deg':35}}})
(OUT/'reader-config.json').write_text(json.dumps({'status':'PRIVATE_CPU_VALIDATION_PENDING','bindings':rows,'models':prep['source_files'],'source_motion':motion,'limits':['No approval or canonical writes.','Static receiver replacement and whole-scene source composition unresolved; no existing static object removed.','Texture fills pending; source-only endpoint geometry retained.','Controlled profile01 patch only; other patches remain startup context.']},indent=2)+'\n')
print(OUT)

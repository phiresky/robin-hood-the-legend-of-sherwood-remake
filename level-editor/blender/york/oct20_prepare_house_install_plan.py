"""Prepare only the reviewed three-house canonical delta; never apply it."""
from pathlib import Path
import json,hashlib,sys,copy
R=Path(__file__).resolve().parents[3];B=R/'level-editor/work/active/york/five-approved-staging-oct20-v1';STAGE=B/'production-stage-v2';OUT=B/'canonical-install-plan-v1';assert not OUT.exists()
sys.path.insert(0,str(R/'level-editor/refinement'))
from asset_index import write_asset_index,validate_asset_index
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def pin(p):return {'path':str(p),'sha256':sha(p)}
def dump(p,j):p.write_text(json.dumps(j,indent=2)+'\n')
stage=json.loads((STAGE/'plan.json').read_text());ids=set(stage['asset_ids']);assert len(ids)==3
browser=B/'production-browser-v3/result.json';b=json.loads(browser.read_text());assert b['status']=='PASS'and set(b['insertedAssets'])==ids and len(b['selectionChecks'])==3;assert any('full page reload' in x for x in b['checks'])
ret=B/'house-retention-bundle-v1/retention-publication-ready-v2.json';retention=json.loads(ret.read_text());assert set(retention['asset_ids'])==ids
for f in retention['files']:assert sha(ret.parent/f['path'])==f['sha256'],f['path']
records=copy.deepcopy(stage['records']);scene=next(Path(r['target'])for r in records if r['target'].endswith('/scenes/york.rhlos-map.json'));LIB=scene.parents[1];ASSETS=LIB/'3d-assets';guards=[]
for row in records:
 row.setdefault('source',None);row.setdefault('new_sha256',None)
 assert sha(row['target'])==row['old_sha256'],row['target']
 if row['source']:assert sha(row['source'])==row['new_sha256']
 guards.append({'path':row['target'],'sha256':row['old_sha256']})
old_scene=json.loads(scene.read_text());new_scene=json.loads((STAGE/'york.rhlos-map.json').read_text());assert {k:v for k,v in old_scene.items()if k!='assetSources'}=={k:v for k,v in new_scene.items()if k!='assetSources'}
old_refs={r['id']:r for r in old_scene['assetSources']};new_refs={r['id']:r for r in new_scene['assetSources']};assert old_refs.keys()==new_refs.keys();assert all(old_refs[k]==new_refs[k]for k in old_refs if k not in ids)
OUT.mkdir();files={str(Path(r['target']).relative_to(ASSETS)):Path(r['source'])if r['source']else None for r in records if Path(r['target']).is_relative_to(ASSETS)}
write_asset_index(ASSETS,target=OUT/'affected-index.json',files=files,descriptors=[f'york/{aid}/asset.json'for aid in sorted(ids)])
affected=json.loads((OUT/'affected-index.json').read_text())['assets'];assert {r['id']for r in affected}==ids
reviewed=json.loads((B/'production-browser-v2/private-index.json').read_text())['assets'];assert {r['id']:r for r in affected}=={r['id']:r for r in reviewed if r['id']in ids}
index=ASSETS/'index.json';index_hash=sha(index);current=json.loads(index.read_text());changes={r['id']:r for r in affected};assert ids<={r['id']for r in current['assets']};merged={**current,'assets':[changes.get(r['id'],r)for r in current['assets']]}
assert {k:v for k,v in merged.items()if k!='assets'}=={k:v for k,v in current.items()if k!='assets'};assert all(a==z for a,z in zip(current['assets'],merged['assets'])if a['id']not in ids);validate_asset_index(ASSETS,merged,files=files)
(OUT/'index.json').write_text(json.dumps(merged,separators=(',',':'),ensure_ascii=False)+'\n');records.append({'source':str(OUT/'index.json'),'target':str(index),'old_sha256':index_hash,'new_sha256':sha(OUT/'index.json'),'operation':'replace','install_order':'LAST'})
assert sha(index)==index_hash
for g in guards:assert sha(g['path'])==g['sha256']
proofs=[browser,B/'production-browser-v3/config.json',B/'production-browser-v3/admission.jsonl',B/'production-browser-v2/strict-loader-result.json',B/'approved-geometry-comparison-v1.json',B/'house-retention-reexport-v1/result.json',ret]
dump(OUT/'plan.json',{'status':'ROOT_INSTALL_REVIEW_READY_NOT_APPLIED','asset_ids':sorted(ids),'records':records,'proofs':[pin(p)for p in proofs],'protected_live_files':guards+[pin(index)],'retention_manifest':pin(ret),'browser_result':pin(browser),'non_target_index_rows_preserved':len(current['assets'])-3,'non_target_scene_references_preserved':len(old_refs)-3,'golden_house_preserved':old_refs['york-central-south-golden-timber-house']==new_refs['york-central-south-golden-timber-house'],'index_policy':'Exactly three reviewed source-of-truth rows replaced in current live index, same order; all unrelated rows and top-level data unchanged. Install index last.','root_apply_requirements':['Acquire existing canonical publication lock and quiesce readers','Recheck all old/source/proof hashes immediately before mutation','Durable rollback copies for every replaced/removed file','Install source files then scene then index; validate actual installed files','Retain installation receipt with editable/source provenance'],'canonical_writes':False,'excluded':['Fog endpoints','Other York assets','New geometry or texture approval']});print(OUT/'plan.json')
